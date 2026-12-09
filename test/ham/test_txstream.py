# SPDX-License-Identifier: GPL-3.0-or-later
"""txstream off the kit: the three modulators are right (their own demodulators read the audio back), and the
push-to-talk engine behaves - the key, the dead-man, the time-out, one transmission at a time, the audit log, and
every refusal. The radio is a stand-in that keeps every sample; the microphone is a function returning audio.

Run: python3 test_txstream.py
"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import json
import os
import sys
import tempfile
import time

import numpy as np

SHARE = os.environ.get('DIGI_SHARE', (REPO + '/share'))
sys.path.insert(0, SHARE)
AUDIT = os.path.join(tempfile.mkdtemp(prefix='ham-'), 'audit.log')
os.environ['DIGI_TX_AUDIT'] = AUDIT
import txlib  # noqa: E402
import txstream as T  # noqa: E402

ok = True


def check(n, c, i=''):
    global ok
    ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))


def refused(fn, *a, **k):
    try:
        fn(*a, **k)
    except (T.Refused, txlib.Refused) as e:
        return str(e)
    return None


def tone(f, n, sr):
    return np.sin(2 * np.pi * f * np.arange(n) / sr)


# ================================================================== the modulators
fs = T.RATE
fm = T.FmMod(fs, dev=2500.0)
# a LOUD tone (peak 3): the deviation must stay ~2.5 kHz because the audio is normalised first, not 3x that
iq = np.concatenate([fm.feed(3.0 * tone(1000, 4800, T.MIC_RATE)) for _ in range(5)])
d = np.angle(iq[1:] * np.conj(iq[:-1])) * fs / (2 * np.pi)
ff = np.fft.rfftfreq(len(d), 1 / fs)
P = np.abs(np.fft.rfft(d * np.hanning(len(d))))
check('FM: a 1 kHz tone demodulates back to 1 kHz', abs(ff[np.argmax(P)] - 1000) < 20, '%.0f Hz' % ff[np.argmax(P)])
check('...held to about 2.5 kHz deviation even for a loud mic (the audio is normalised)',
      2200 < np.max(np.abs(d[2000:-2000])) < 2800, '%.0f Hz' % np.max(np.abs(d[2000:-2000])))
check('...the carrier is continuous across blocks (no phase jump)',
      np.max(np.abs(np.diff(np.angle(iq))[np.abs(np.diff(np.angle(iq))) < np.pi])) < 0.5)

# CTCSS: a repeater access tone rides under the voice. With silence into the mic, the sub-tone must still be there.
fmt = T.FmMod(fs, dev=2500.0, tone=100.0)
iqt = np.concatenate([fmt.feed(np.zeros(4800)) for _ in range(6)])
dt = np.angle(iqt[1:] * np.conj(iqt[:-1])) * fs / (2 * np.pi)
fft2 = np.fft.rfftfreq(len(dt), 1 / fs)
Pt = np.abs(np.fft.rfft(dt * np.hanning(len(dt))))
check('FM CTCSS: a 100 Hz sub-tone is sent when the card has a tone set', abs(fft2[np.argmax(Pt)] - 100) < 8,
      '%.1f Hz' % fft2[np.argmax(Pt)])
check('...at about 15% of deviation, under the voice', 300 < np.max(np.abs(dt[2000:-2000])) < 450,
      '%.0f Hz' % np.max(np.abs(dt[2000:-2000])))
fmn = T.FmMod(fs, dev=2500.0)
iqn = np.concatenate([fmn.feed(np.zeros(4800)) for _ in range(6)])
dn = np.angle(iqn[1:] * np.conj(iqn[:-1])) * fs / (2 * np.pi)
check('...and silence stays silent when no CTCSS tone is set', np.max(np.abs(dn[2000:-2000])) < 20,
      '%.1f Hz' % np.max(np.abs(dn[2000:-2000])))


def sideband(mod, f0=1000):
    iq = np.concatenate([mod.feed(tone(f0, 4800, T.MIC_RATE)) for _ in range(6)])
    sp = np.fft.fftshift(np.abs(np.fft.fft(iq * np.hanning(len(iq)))))
    frq = np.fft.fftshift(np.fft.fftfreq(len(iq), 1 / fs))
    def near(x):
        return sp[(frq > x - 200) & (frq < x + 200)].max()
    return frq[np.argmax(sp)], 20 * np.log10(near(f0) / (near(-f0) + 1e-9))


pk, supp = sideband(T.SsbMod(fs, usb=True))
check('SSB USB: a 1 kHz tone is the upper sideband (+1 kHz)', abs(pk - 1000) < 30, '%.0f Hz' % pk)
check('...with the other sideband well down (>35 dB)', supp > 35, '%.0f dB' % supp)
pk, _ = sideband(T.SsbMod(fs, usb=False))
check('SSB LSB: the lower sideband (-1 kHz)', abs(pk + 1000) < 30, '%.0f Hz' % pk)

cw = T.CwMod(fs)
cw.key(True)
up = cw.feed(fs // 10)
cw.key(False)
dn = cw.feed(fs // 10)
cf = np.fft.fftfreq(len(up), 1 / fs)[np.argmax(np.abs(np.fft.fft(up)))]
check('CW: a keyed carrier offset by the sidetone (700 Hz)', abs(cf - T.CW_TONE) < 20, '%.0f Hz' % cf)
check('...it ramps up from silence (no click) and ramps back down',
      abs(up[0]) < 0.05 and abs(up[-1]) > 0.8 and abs(dn[-1]) < 0.05, (abs(up[0]), abs(up[-1]), abs(dn[-1])))

# ================================================================== the push-to-talk engine (a stand-in radio)
RADIO = {'open': 0, 'close': 0, 'iq': [], 'label': 'stand-in'}


def mk():
    RADIO['open'] = RADIO['close'] = 0
    RADIO['iq'] = []
    return T.Stream(mic=lambda: tone(1000, T.BLOCK, T.MIC_RATE),
                    open_radio=lambda mhz, gain, rate: (RADIO.__setitem__('open', RADIO['open'] + 1), RADIO['label'])[1],
                    send=lambda iq: (RADIO['iq'].append(np.asarray(iq)), time.sleep(0.004))[0] if True else None,
                    close_radio=lambda: RADIO.__setitem__('close', RADIO['close'] + 1))


def log_lines():
    try:
        return [json.loads(x) for x in open(AUDIT)]
    except OSError:
        return []


# a normal over: key down, hold with heartbeats, key up
s = mk()
r = s.start(146.52, mode='fm', max_ptt=10)
check('key-down starts the stream and says what it is', r['on'] and r['mode'] == 'fm' and r['mhz'] == 146.52, r)
check('...and takes the one-transmission-at-a-time flag', txlib._busy[0] is True)
for _ in range(6):
    time.sleep(0.05)
    s.beat()
st = s.state()
check('while held it reports the mode, the frequency and the time left', st['on'] and st['mode'] == 'fm'
      and 0 < st['left_s'] <= 10, st)
time.sleep(0.05)
s.stop()
time.sleep(0.2)
check('key-up ends it, the radio was opened once and closed once', RADIO['open'] == 1 and RADIO['close'] == 1,
      (RADIO['open'], RADIO['close']))
check('...the flag is given back', txlib._busy[0] is False)
check('...and samples were actually sent', sum(len(x) for x in RADIO['iq']) > 0)
line = log_lines()[-1]
check('the over is one line in the audit log: the mode, the frequency, how long',
      line['kind'] == 'ham:fm' and line['mhz'] == 146.52 and line['secs'] > 0, line)
# what the radio got is FM of the mic tone
iq = np.concatenate(RADIO['iq'])
d = np.angle(iq[1:] * np.conj(iq[:-1])) * fs / (2 * np.pi)
fp = np.fft.rfftfreq(len(d), 1 / fs)[np.argmax(np.abs(np.fft.rfft(d * np.hanning(len(d)))))]
check('...and what went to the radio is the mic audio, FM-modulated (1 kHz back)', abs(fp - 1000) < 30, '%.0f Hz' % fp)

# the dead-man: key down, then NO heartbeats - it ends itself
old_dm = T.DEADMAN
T.DEADMAN = 0.3
s = mk()
s.start(146.52, mode='fm', max_ptt=10)
time.sleep(0.7)                                    # longer than DEADMAN, with no beat
check('the dead-man ends the stream when the heartbeats stop (the page went away)', s.state()['on'] is False
      and txlib._busy[0] is False)
check('...logged as lost the page', 'lost the page' in log_lines()[-1]['detail'], log_lines()[-1]['detail'])
T.DEADMAN = old_dm

# the time-out: hold with heartbeats, but past the limit
s = mk()
s.start(146.52, mode='fm', max_ptt=0.4)
t0 = time.time()
while time.time() - t0 < 1.0:
    s.beat()
    time.sleep(0.03)
check('the time-out drops the carrier even while the key is held', s.state()['on'] is False)
check('...logged as time-out', 'time-out' in log_lines()[-1]['detail'], log_lines()[-1]['detail'])

# CW keying within an over
s = mk()
s.start(50.1, mode='cw', max_ptt=5)
time.sleep(0.1)
s.cw_key(False)
time.sleep(0.1)
s.cw_key(True)
time.sleep(0.1)
s.stop()
time.sleep(0.2)
check('CW keys an over and logs it', log_lines()[-1]['kind'] == 'ham:cw', log_lines()[-1]['kind'])

# ================================================================== the refusals
check('no radio (the kit today): the default open refuses and says why',
      'no radio with a transmit channel' in (refused(T.Stream().start, 146.52, 'fm') or ''))
# one at a time
txlib._busy[0] = True
check('a second key-down while busy is refused', 'already running' in (refused(mk().start, 146.52, 'fm') or ''))
txlib._busy[0] = False
for mhz, why in ((433.92, 'an ISM centre, not a ham band'), (14.2, 'HF, below the Lime\'s TX floor'),
                 (121.5, 'aviation'), (99.5, 'FM broadcast')):
    check('%g MHz is refused (%s)' % (mhz, why), refused(mk().start, mhz, 'fm') is not None)
check('6 m, 2 m and 70 cm are allowed bands', all(T.check_tx_band(m) == m for m in (50.2, 146.52, 446.0)))
check('a mode it does not have is refused', 'modes are' in (refused(mk().start, 146.52, 'am') or ''))
check('the time-out cannot be set above the 3-minute ceiling',
      T.check_ptt_secs(999) == T.MAX_PTT_CEIL and T.check_ptt_secs(60) == 60)
check('the gain ceiling is txlib\'s', refused(mk().start, 146.52, 'fm', gain=99) is not None)

# ================================================================== it says what it is, and on whose licence
src = open(os.path.join(SHARE, 'txstream.py'), encoding='utf-8').read()
check('it documents the three ways an over ends', all(w in src for w in ('THE KEY', 'THE DEAD-MAN', 'THE TIME-OUT')))
check('...and that nothing transmits until the Lime, and the licence is the operator\'s',
      'no transmit-capable radio on this kit until the LimeSDR' in src and 'that is the operator' in src)

print('\nALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
