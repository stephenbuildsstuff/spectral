# SPDX-License-Identifier: GPL-3.0-or-later
"""The VOR bearing decoder, against audio built for a known radial."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import sys
sys.path.insert(0, (REPO + '/share'))
import numpy as np
import vorrx

ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))

def err(got, want):
    d = (got - want + 180) % 360 - 180
    return abs(d)

# --- a known radial comes back
for want in (0, 45, 90, 137, 180, 270, 359):
    a = vorrx.synth(want, secs=1.0)
    r = vorrx.bearing_from_audio(a)
    check('radial %d comes back within 1 degree' % want, err(r['radial'], want) < 1.0,
          '%.1f (off by %.2f)' % (r['radial'], err(r['radial'], want)))

check('...and the reciprocal is reported too',
      err(vorrx.bearing_from_audio(vorrx.synth(90, secs=1.0))['to'], 270) < 1.0)

# --- with noise on it
for snr_noise, lim in ((0.01, 2.0), (0.05, 5.0), (0.15, 15.0)):
    a = vorrx.synth(212, secs=1.0, noise=snr_noise)
    r = vorrx.bearing_from_audio(a)
    check('noise %.2f: still within %g degrees' % (snr_noise, lim), err(r['radial'], 212) < lim,
          '%.1f (off by %.2f)' % (r['radial'], err(r['radial'], 212)))

# --- a narrow receiver filter has cut the subcarrier: it must refuse, not guess
a = vorrx.synth(45, secs=1.0, sub_depth=0.0)
try:
    vorrx.bearing_from_audio(a); check('no subcarrier is refused', False, 'it gave a bearing anyway')
except vorrx.Refused as exc:
    check('no subcarrier is refused, and says to widen the filter', 'widen' in str(exc), str(exc)[:70])

a = vorrx.synth(45, secs=1.0, var_depth=0.0)
try:
    vorrx.bearing_from_audio(a); check('no 30 Hz variable is refused', False, 'it gave a bearing anyway')
except vorrx.Refused as exc:
    check('no 30 Hz variable is refused', True, str(exc)[:60])

try:
    vorrx.bearing_from_audio(np.zeros(2400)); check('too little sound is refused', False, 'no')
except vorrx.Refused as exc:
    check('too little sound is refused', True, str(exc)[:40])
try:
    vorrx.bearing_from_audio(np.random.default_rng(1).normal(0, 0.2, 48000))
    check('plain noise is refused', False, 'it gave a bearing for noise')
except vorrx.Refused as exc:
    check('plain noise is refused', True, str(exc)[:60])

# --- the streaming decoder
d = vorrx.Decoder()
a = (vorrx.synth(123, secs=4.0) * 32000).astype('<i2').tobytes()
for i in range(0, len(a), 1472):
    d.feed(a[i:i + 1472])
s = d.state()
check('the streaming decoder reads the radial', err(s['radial'], 123) < 1.0, s['radial'])
check('...averages several readings', s['readings'] >= 3, s['readings'])
check('...the average is right too', err(s['mean'], 123) < 1.0, s['mean'])
check('...and reports how much they disagree', s['spread'] is not None and s['spread'] < 2.0, s['spread'])
check('...with no error standing', s['err'] is None, s['err'])
check('the state says how long a reading takes', s['block_secs'] == 1.0, s['block_secs'])

# a signal that goes away: the last bearing stays but the error says what is wrong now
d.feed((vorrx.synth(123, secs=2.0, sub_depth=0.0) * 32000).astype('<i2').tobytes())
s2 = d.state()
check('when the subcarrier goes, the error says so', s2['err'] and 'widen' in s2['err'], s2['err'])
check('...and the last good bearing is still there', err(s2['radial'], 123) < 1.0, s2['radial'])

# --- a moving aircraft: the bearing follows
d2 = vorrx.Decoder()
for deg in (10, 20, 30, 40):
    d2.feed((vorrx.synth(deg, secs=1.0) * 32000).astype('<i2').tobytes())
check('a changing radial is followed', err(d2.state()['radial'], 40) < 1.5, d2.state()['radial'])
check('...and the spread shows the readings disagree while it moves', d2.state()['spread'] > 5,
      d2.state()['spread'])

# --- the station's Morse ident, read with the same machinery as Morse RX
import cwrx
a = vorrx.synth(90, secs=6.0, ident='DAL', wpm=12)
c = cwrx.Decoder(tone=vorrx.IDENT_TONE)
for i in range(0, len(a), 4800):
    c.feed(a[i:i + 4800])
got = c.flush().strip()
check('the 1020 Hz ident reads back as the callsign', 'DAL' in got, repr(got))
check('...and the bearing still works with the ident on it',
      err(vorrx.bearing_from_audio(a[:48000])['radial'], 90) < 1.5,
      vorrx.bearing_from_audio(a[:48000])['radial'])

# --- what the module says about itself
check('it says it is receive only', 'nothing here transmits' in vorrx.__doc__)
check('...and that the bearing is magnetic', 'MAGNETIC' in vorrx.__doc__ or 'magnetic' in vorrx.__doc__)
check('the subcarrier and deviation are the published ones',
      vorrx.SUBCARRIER == 9960.0 and vorrx.DEVIATION == 480.0 and vorrx.TONE == 30.0)

print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
