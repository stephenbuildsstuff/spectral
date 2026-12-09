# SPDX-License-Identifier: GPL-3.0-or-later
"""iqtrim: the envelope, the suggested cut, and what it refuses. Synthetic recordings only."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import math, os, struct, sys, tempfile, wave
sys.path.insert(0, (REPO + '/share'))
import iqtrim

ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))

D = tempfile.mkdtemp(prefix='iqtrim-')

def make(name, rate, ch, secs, bursts, amp=12000, noise=60):
    """A WAV of `secs` of quiet noise with sine bursts: (t0, t1) or (t0, t1, amplitude)."""
    p = os.path.join(D, name)
    n = int(rate * secs)
    import random
    random.seed(7)
    out = bytearray()
    for i in range(n):
        t = i / float(rate)
        on = next((b[2] if len(b) > 2 else amp for b in bursts if b[0] <= t < b[1]), 0)
        v = int(on * math.sin(2 * math.pi * 1000 * t)) if on else 0
        for c in range(ch):
            s = max(-32768, min(32767, v + random.randint(-noise, noise)))
            out += struct.pack('<h', s)
    with wave.open(p, 'wb') as w:
        w.setnchannels(ch); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(bytes(out))
    return p

# --- an IQ-style capture: 6 s, a burst from 2.0 to 2.6
iq = make('baseband_433920000Hz_20261201_000000.wav', 48000, 2, 6.0, [(2.0, 2.6)])
r = iqtrim.look(iq)
check('it reads the recording', r['rate'] == 48000 and r['channels'] == 2 and abs(r['secs'] - 6.0) < 0.05, (r['rate'], r['secs']))
check('...and calls it IQ by its name', r['kind'] == 'iq', r['kind'])
check('the floor is well below the peak', r['peak'] - r['floor'] > 20, (r['floor'], r['peak']))
check('the burst is found', r['active'] > 0, r['active'])
check('...the cut starts just before it', 1.6 <= r['t0'] <= 2.05, r['t0'])
check('...and ends just after it', 2.55 <= r['t1'] <= 3.0, r['t1'])
check('...keeping about a second, not six', 0.6 <= r['keep_secs'] <= 1.4, r['keep_secs'])
check('...and saying what that saves', r['saves_bytes'] > r['keep_bytes'], (r['keep_bytes'], r['saves_bytes']))
check('the envelope has one character a slice', len(r['bars']) == r['slices'], (len(r['bars']), r['slices']))
# the burst is 2.0-2.6 s of a 6 s file, so it belongs a third of the way along, not in the middle
lo, hi = int(r['slices'] * 2.0 / 6), int(r['slices'] * 2.6 / 6)
check('the envelope is tall exactly where the burst is',
      r['bars'][lo + 1:hi - 1].strip() != '' and r['bars'][:lo - 2].strip() == '' and r['bars'][hi + 2:].strip() == '',
      repr(r['bars'][lo - 4:hi + 4]))
check('the whole file was read, not sampled', r['sampled'] is False)

# --- the cut itself
c = iqtrim.cut(iq, r['t0'], r['t1'])
check('the trimmed copy is written beside it', os.path.isfile(os.path.join(D, c['name'])), c['name'])
check('...under a new name, not over the original', c['name'] != os.path.basename(iq) and 'trim' in c['name'], c['name'])
check('...the original is untouched', abs(iqtrim.look(iq)['secs'] - 6.0) < 0.05)
with wave.open(os.path.join(D, c['name'])) as w:
    check('...same rate and channels', w.getframerate() == 48000 and w.getnchannels() == 2)
    check('...and it is the length asked for', abs(w.getnframes() / 48000.0 - (r['t1'] - r['t0'])) < 0.02,
          w.getnframes() / 48000.0)
check('...and much smaller', c['bytes'] < os.path.getsize(iq) / 3, (c['bytes'], os.path.getsize(iq)))
r2 = iqtrim.look(os.path.join(D, c['name']))
check('the trimmed copy still carries the signal', r2['peak'] - r2['floor'] > 10, (r2['floor'], r2['peak']))
c2 = iqtrim.cut(iq, r['t0'], r['t1'])
check('a second trim does not overwrite the first', c2['name'] != c['name'], (c['name'], c2['name']))

# --- an audio recording trims the same way
au = make('20261201_000000_162.550MHz_NFM.wav', 22050, 1, 4.0, [(0.5, 1.0), (3.0, 3.4)])
ra = iqtrim.look(au)
check('an audio recording works too', ra['kind'] == 'audio' and ra['channels'] == 1, (ra['kind'], ra['channels']))
check('...two bursts are spanned from the first to the last', ra['t0'] < 0.6 and ra['t1'] > 3.3, (ra['t0'], ra['t1']))

# --- the threshold and the padding do something
# one faint burst and one loud one: a low threshold spans both, a high one keeps only the loud one
two = make('baseband_433920000Hz_two.wav', 24000, 2, 6.0, [(1.0, 1.4, 700), (4.0, 4.4, 14000)])
low, high = iqtrim.look(two, over=4, pad_ms=0), iqtrim.look(two, over=25, pad_ms=0)
check('a low threshold spans both bursts', low['t0'] < 1.5 and low['t1'] > 4.3, (low['t0'], low['t1']))
check('...and a high one keeps only the loud one', high['t0'] > 3.5 and high['t1'] > 4.3, (high['t0'], high['t1']))
check('...so a higher threshold really keeps less', high['keep_secs'] < low['keep_secs'],
      (high['keep_secs'], low['keep_secs']))
pad = iqtrim.look(iq, pad_ms=1000)
check('more padding keeps more', pad['keep_secs'] > r['keep_secs'], (pad['keep_secs'], r['keep_secs']))
check('the threshold is clamped, not trusted', iqtrim.look(iq, over=999)['over'] == iqtrim.OVER_MAX
      and iqtrim.look(iq, over=-5)['over'] == iqtrim.OVER_MIN)
check('the padding is clamped too', iqtrim.look(iq, pad_ms=99999)['pad_ms'] == iqtrim.PAD_MAX_MS)

# --- a recording with nothing in it
q = make('baseband_433920000Hz_quiet.wav', 8000, 2, 2.0, [])
rq = iqtrim.look(q)
check('a recording with nothing in it says so', rq['all_quiet'] is True and rq['keep_secs'] == 0, (rq['all_quiet'], rq['keep_secs']))

# --- what it refuses
for name, fn in (('a file that is not there', lambda: iqtrim.look(os.path.join(D, 'nope.wav'))),
                 ('something that is not a WAV', lambda: iqtrim.look(__file__)),
                 ('a cut of zero length', lambda: iqtrim.cut(iq, 1.0, 1.0)),
                 ('a backwards cut', lambda: iqtrim.cut(iq, 2.0, 1.0))):
    try:
        fn(); check('refuses ' + name, False, 'it did not refuse')
    except iqtrim.Refused as exc:
        check('refuses ' + name, True, str(exc)[:46])
    except Exception as exc:
        check('refuses ' + name, False, 'raised %s instead' % type(exc).__name__)

# --- 8-bit is refused rather than mangled
p8 = os.path.join(D, 'eight_bit.wav')
with wave.open(p8, 'wb') as w:
    w.setnchannels(1); w.setsampwidth(1); w.setframerate(8000); w.writeframes(bytes(8000))
try:
    iqtrim.look(p8); check('refuses an 8-bit recording', False, 'it did not refuse')
except iqtrim.Refused as exc:
    check('refuses an 8-bit recording', True, str(exc)[:40])

# --- the name generator
names = [n for _, n in zip(range(4), iqtrim.out_name('baseband_433920000Hz_20261201_000000.wav'))]
check('names are generated in order', names[:3] == ['baseband_433920000Hz_20261201_000000_trim.wav',
                                                    'baseband_433920000Hz_20261201_000000_trim2.wav',
                                                    'baseband_433920000Hz_20261201_000000_trim3.wav'], names[:2])
check('...and trimming a trim does not stack suffixes',
      next(iter(iqtrim.out_name('x_file_trim2.wav'))) == 'x_file_trim.wav',
      next(iter(iqtrim.out_name('x_file_trim2.wav'))))
check('...and every name is one the recordings list accepts',
      all(iqtrim.NAME_OK.fullmatch(n) for n in names), names)

print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
