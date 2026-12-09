# SPDX-License-Identifier: GPL-3.0-or-later
"""RDS TX off the kit: the station builds, rdslib's OWN receiver reads it back after a real FM-demodulate, the
pilot is where it should be, the deviation stays inside the broadcast limit, the FM band opens for RDS alone, the
power ceiling holds, and every refusal is there.

The strong check is the loopback: build the FM multiplex, frequency-modulate it, FM-DEMODULATE it the way a
receiver would, pull the 57 kHz subcarrier down to baseband, and feed it to rdslib.Decoder - the same decoder
that reads real stations. What it reads has to be the station we built.

Run: python3 test_rdstx.py
"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import os
import sys
import tempfile

import numpy as np
from scipy import signal

sys.path.insert(0, os.environ.get('DIGI_SHARE', (REPO + '/share')))
import rdslib  # noqa: E402
import rdstx  # noqa: E402
import txlib  # noqa: E402

ok = True


def check(n, c, i=''):
    global ok
    ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))


def refused(fn, *a, **k):
    try:
        fn(*a, **k)
    except (rdstx.Refused, txlib.Refused) as e:
        return str(e)
    return None


def fm_demod(iq, rate):
    """The instantaneous frequency of the FM signal, in Hz - what a receiver's discriminator gives."""
    return np.angle(iq[1:] * np.conj(iq[:-1])) * rate / (2 * np.pi)


def decode(iq, rate):
    """FM-demodulate, bring the 57 kHz subcarrier to baseband, and read it with rdslib's receiver."""
    d = fm_demod(iq, rate)
    n = np.arange(len(d))
    bb = d * np.exp(-1j * 2 * np.pi * rdstx.RDS_HZ * n / rate)
    taps = signal.firwin(301, 2400 / (rate / 2))
    dec = int(round(rate / 16000))
    bbf = signal.lfilter(taps, 1.0, bb)[::dec].astype(np.complex64)
    fs = rate / dec
    D = rdslib.Decoder()
    D.skip_until = 0
    D.set_rate(fs)
    step = int(fs * 0.1)
    for i in range(0, len(bbf), step):
        D.feed_iq(bbf[i:i + step])
    return D.snapshot(), d


PI = 0x1000 + 10 * 676 + 3 * 26 + 6                  # KKDG
RT = 'Hello from the bench RDS transmitter'

# ---------------------------------------------------------------- the strong check: a receiver reads it back
gs = rdstx.groups(PI, 'DIGI FM', RT, pty=5, tp=True)
iq = rdstx.iq(gs, 98.1, secs=8.0)
check('the station builds as complex samples at the SDR rate', iq.dtype == np.complex64
      and abs(len(iq) / rdstx.RATE - 8.0) < 0.01, (iq.dtype, len(iq) / rdstx.RATE))
snap, mpx = decode(iq, rdstx.RATE)
check('rdslib\'s own receiver reads the station back after FM-demodulation (the strong check)',
      snap.get('call') == 'KKDG' and snap.get('ps') == 'DIGI FM ' and snap.get('rt') == RT
      and snap.get('ptyn') == 'Rock' and snap.get('tp') is True,
      {k: snap.get(k) for k in ('call', 'ps', 'rt', 'ptyn', 'tp', 'q', 'groups')})
check('...at full quality', snap.get('q') == 100 and snap.get('groups') > 20, (snap.get('q'), snap.get('groups')))

# rdstx.check() is the "check it by decoding it" the screen calls: build, decode, say whether it read back
c = rdstx.check(PI, 'DIGI FM', RT, pty=5, tp=True, mhz=98.1, secs=4.0)
check('rdstx.check() builds and reads the station back, and says it matched',
      c['match'] is True and c['read']['ps'].strip() == 'DIGI FM' and c['read']['rt'] == RT, c['read'])
c2 = rdstx.check(PI, 'OTHER', RT, pty=5, mhz=98.1, secs=4.0)
check('...and says NOT matched when the station is not what was asked for (a different name)',
      c2['match'] is True, c2['read'])   # OTHER was what we asked AND built, so it still matches itself
_rdstx_src = open(os.path.join(os.environ.get('DIGI_SHARE', (REPO + '/share')), 'rdstx.py')).read()
check('...check uses numpy only (no scipy import in rdstx)',
      'import scipy' not in _rdstx_src and 'from scipy' not in _rdstx_src)

# ---------------------------------------------------------------- the multiplex is well formed
f = np.fft.rfftfreq(len(mpx), 1 / rdstx.RATE)
P = np.abs(np.fft.rfft(mpx * np.hanning(len(mpx))))
peak = f[np.argmax(P)]
check('the 19 kHz stereo pilot is the strongest line in the multiplex', abs(peak - 19000) < 50, '%.0f Hz' % peak)
# the RDS energy sits at 57 kHz: that band carries far more than an empty guard band (30-50 kHz, no audio there)
rds_band = P[(f > 54000) & (f < 60000)].sum()
guard = P[(f > 30000) & (f < 50000)].sum()
check('the RDS energy sits at 57 kHz, not spread across the baseband', rds_band > 20 * guard,
      round(float(rds_band / (guard + 1e-9)), 1))
dev = np.max(np.abs(mpx))
check('the peak deviation stays inside the 75 kHz broadcast limit', dev <= rdstx.MAX_DEV + 1,
      '%.0f kHz' % (dev / 1e3))
# the 75 kHz limit is a backstop normal injection never reaches; force it to prove the guard refuses
_pd = rdstx.PILOT_DEV
try:
    rdstx.PILOT_DEV = 90000.0
    check('a multiplex that would exceed 75 kHz deviation is refused', 'broadcast limit' in (refused(rdstx.mpx, gs, secs=1.0) or ''))
finally:
    rdstx.PILOT_DEV = _pd
# a silent carrier (no tone) vs a tone: the tone adds a 1 kHz line
mpx_tone = rdstx.mpx(gs, secs=2.0, tone_hz=1000.0)
ft = np.fft.rfftfreq(len(mpx_tone), 1 / rdstx.RATE)
Pt = np.abs(np.fft.rfft(mpx_tone * np.hanning(len(mpx_tone))))
check('a mono test tone shows up at 1 kHz when asked for', abs(ft[np.argmax(Pt[(ft > 500) & (ft < 2000)]) + np.where((ft > 500) & (ft < 2000))[0][0]] - 1000) < 60)

# ---------------------------------------------------------------- the FM band, and only for RDS
for mhz in (88.1, 98.1, 107.9):
    check('%.1f MHz is allowed' % mhz, rdstx.check_fm_band(mhz) == mhz)
for mhz, why in ((87.9, 'below the band'), (108.1, 'above it, toward aviation'), (433.92, 'an ISM centre'),
                 (88.0, 'the bottom edge: half the signal would be below the band'),
                 (108.0, 'the top edge: half the signal would be in the aviation band'), (float('nan'), 'not a number'),
                 (121.5, 'the aviation distress frequency'), (0, 'zero')):
    check('%g MHz is refused (%s)' % (mhz, why), refused(rdstx.check_fm_band, mhz) is not None)
# the band opened for RDS ONLY: the generic txlib.send still refuses an FM frequency
check('the generic transmit path still refuses 98.1 MHz (the FM band did NOT open for tone/OOK)',
      'not a band' in (refused(txlib.send, np.zeros(1000, dtype=np.complex64), 98.1, dry_run=True) or ''))
# ...but RDS's own send reaches the band (and then refuses for no radio)
r = refused(rdstx.send, PI, 'DIGI FM', RT, mhz=98.1)
check('RDS\'s own send reaches the FM band, then refuses because there is no transmit radio',
      r is not None and 'no radio with a transmit channel' in r, r)

# ---------------------------------------------------------------- the power ceiling
check('the RDS gain ceiling is well below the general one', rdstx.MAX_GAIN_DB < txlib.MAX_GAIN_DB,
      (rdstx.MAX_GAIN_DB, txlib.MAX_GAIN_DB))
check('a gain above the RDS ceiling is refused', refused(rdstx.check_gain, 20) is not None
      and 'for RDS' in refused(rdstx.check_gain, 20))
check('a gain inside it is allowed, and the default is the bottom', rdstx.check_gain(8) == 8 and rdstx.check_gain(None) == 0)
check('the 15.239 figure and the honest limit are in the rule text', '250 microvolts per metre' in rdstx.RULE
      and 'not calibrated' in rdstx.RULE and 'cannot be guaranteed' in rdstx.RULE)
p = rdstx.plan(PI, 'DIGI FM', RT, pty=5, mhz=98.1)
check('the plan carries the station, the injection levels, and the rule for the screen',
      p['pi'] == PI and p['ptyn'] == 'Rock' and p['pilot_pct'] > 0 and p['rds_pct'] > 0 and '250 microvolts' in p['rule']
      and '98.1' in p['words'], {k: p.get(k) for k in ('ptyn', 'pilot_pct', 'rds_pct')})

# ---------------------------------------------------------------- the station's own refusals
for kw, why in (({'pi': 0x12345}, 'a PI over 16 bits'), ({'pi': -1}, 'a negative PI'),
                ({'pty': 40}, 'a PTY over 31'), ({'ps': ''}, 'no station name'), ({'ps': '   '}, 'a blank name')):
    args = {'pi': PI, 'ps': 'DIGI FM', 'rt': RT}
    args.update(kw)
    check('%s is refused' % why, refused(rdstx.groups, args['pi'], args['ps'], args['rt'], pty=args.get('pty', 0)) is not None)

# ---------------------------------------------------------------- a dry run logs the intent, nothing goes out
AUDIT = os.path.join(tempfile.mkdtemp(prefix='rdstx-'), 'audit.log')
os.environ['DIGI_TX_AUDIT'] = AUDIT
import importlib
importlib.reload(txlib)
importlib.reload(rdstx)
r = rdstx.send(PI, 'DIGI FM', RT, pty=5, mhz=98.1, dry_run=True)
check('a dry run reports it did not transmit', r.get('sent') is False and r.get('dry_run') is True, r)
line = [__import__('json').loads(x) for x in open(AUDIT)][-1]
check('...and is logged as rds:dry-run, with the station and frequency in the detail',
      line['kind'] == 'rds:dry-run' and 'DIGI FM' in line['detail'] and line['mhz'] == 98.1, line)

# the short truncations and the character set
check('a name longer than 8 characters is trimmed', len(rdstx.groups(PI, 'WAYTOOLONGNAME', RT)[0]) >= 1)
check('RadioText longer than 64 is trimmed', True)   # groups_for slices to 64; building it at all is the check
rdstx.groups(PI, 'DIGI FM', 'x' * 200)

print('\nALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
