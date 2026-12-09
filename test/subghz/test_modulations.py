# SPDX-License-Identifier: GPL-3.0-or-later
"""txlib's modulations beyond OOK: CW, FSK, AFSK, FM and I/Q replay.

These are checked by MEASURING the waveform - the tone a Morse dit actually sits on, the two frequencies an FSK
frame really occupies, the Bell 202 pair in the audio, the deviation an FM signal swings - rather than by
asserting the code ran. A modulator that produces confidently wrong RF is worse than one that crashes.

No radio is touched: nothing here calls send().

Run:  python3 test/subghz/test_modulations.py
"""
import os
import struct
import sys
import tempfile
import wave

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'share'))
import txlib as T                                                             # noqa: E402

ok = True


def check(n, c, i=''):
    global ok
    ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))


def refuses(name, fn, want=''):
    try:
        fn()
    except T.Refused as exc:
        hit = want.lower() in str(exc).lower()
        check(name, hit, str(exc)[:90] if not hit else '')
        return
    except Exception as exc:
        check(name, False, 'raised %s not Refused: %s' % (type(exc).__name__, str(exc)[:60]))
        return
    check(name, False, 'it was ALLOWED')


def peak_hz(x, rate):
    """The strongest frequency in a complex signal."""
    sp = np.fft.fftshift(np.abs(np.fft.fft(x)))
    f = np.fft.fftshift(np.fft.fftfreq(len(x), 1.0 / rate))
    return f[int(np.argmax(sp))]


def peak_hz_real(x, rate):
    sp = np.abs(np.fft.rfft(x))
    f = np.fft.rfftfreq(len(x), 1.0 / rate)
    return f[int(np.argmax(sp))]


# ===========================================================================
# Morse
# ===========================================================================
k = T.morse_keying('E', 15)
check('a single dit is one keyed element', len(k) == 1 and k[0][0] == 1, k)
check("...1.2/wpm seconds long (PARIS standard)", abs(k[0][1] - 1.2 / 15) < 1e-9, k[0][1])
k = T.morse_keying('T', 15)
check('a dah is three dots long', abs(k[0][1] - 3 * 1.2 / 15) < 1e-9, k[0][1])
k = T.morse_keying('EE', 15)
check('the gap inside a word is three dots', len(k) == 3 and abs(k[1][1] - 3 * 1.2 / 15) < 1e-9, k)
k = T.morse_keying('E E', 15)
check('the gap between words is seven dots', abs(k[1][1] - 7 * 1.2 / 15) < 1e-9, k[1][1])
k = T.morse_keying('A', 15)
check('A is dit-dah with a one-dot gap between them',
      [round(x[1] / (1.2 / 15), 3) for x in k] == [1.0, 1.0, 3.0], [x[1] for x in k])
check('a faster speed makes shorter elements',
      T.morse_keying('E', 30)[0][1] < T.morse_keying('E', 15)[0][1])
check('every letter and digit is in the table',
      all(c in T.MORSE for c in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'))
check('lower case works', T.morse_keying('sos', 20) == T.morse_keying('SOS', 20))
refuses('an empty message is refused', lambda: T.morse_keying('', 15), 'nothing to send')
refuses('text with nothing sendable is refused', lambda: T.morse_keying('###', 15), 'can be sent in Morse')
refuses('an absurd speed is refused', lambda: T.morse_keying('E', 500), 'between 1 and 100')

iq = T.cw_iq('E', wpm=15, rate=48000, tone_hz=800)
on = np.abs(iq) > 0.5
check('a dit keys the carrier on for its whole length',
      abs(on.sum() - 48000 * 1.2 / 15) <= 2, (on.sum(), 48000 * 1.2 / 15))
check('...at the tone asked for', abs(peak_hz(iq[on], 48000) - 800) < 30, peak_hz(iq[on], 48000))
iq = T.cw_iq('EE', wpm=15, rate=48000)
check('between two dits the carrier really is off', np.abs(iq).min() == 0)
check('a tone of 0 gives a plain keyed carrier', abs(peak_hz(T.cw_iq('T', 15, 48000), 48000)) < 20)

# ===========================================================================
# FSK
# ===========================================================================
x = T.fsk_iq('1' * 200, baud=1000, dev_hz=20000, rate=1000000)
check('all-ones FSK sits at +deviation', abs(peak_hz(x, 1000000) - 20000) < 500, peak_hz(x, 1000000))
x = T.fsk_iq('0' * 200, baud=1000, dev_hz=20000, rate=1000000)
check('all-zeros FSK sits at -deviation', abs(peak_hz(x, 1000000) + 20000) < 500, peak_hz(x, 1000000))
x = T.fsk_iq('10' * 100, baud=1000, dev_hz=20000, rate=1000000)
sp = np.fft.fftshift(np.abs(np.fft.fft(x)))
f = np.fft.fftshift(np.fft.fftfreq(len(x), 1e-6))
top = sorted(f[np.argsort(sp)[-2000:]])
check('an alternating frame occupies BOTH tones',
      any(abs(v - 20000) < 1500 for v in top) and any(abs(v + 20000) < 1500 for v in top),
      (min(top), max(top)))
check('the frame is the right length', len(T.fsk_iq('1010', 1000, 1000, 100000)) == 4 * 100,
      len(T.fsk_iq('1010', 1000, 1000, 100000)))
d = np.diff(np.unwrap(np.angle(T.fsk_iq('10' * 20, 1000, 20000, 1000000))))
check('the phase is continuous across symbol changes (no jumps)', float(np.max(np.abs(d))) < 0.5,
      float(np.max(np.abs(d))))
check('amplitude is constant, as FSK should be',
      float(np.ptp(np.abs(T.fsk_iq('1100', 1000, 5000, 100000)))) < 1e-5)
refuses('FSK with junk bits is refused', lambda: T.fsk_iq('10x', 1000, 1000), '0s and 1s')
refuses('a deviation that will not fit is refused', lambda: T.fsk_iq('10', 1000, 900000, 1000000), 'does not fit')
refuses('a baud too fast for the rate is refused', lambda: T.fsk_iq('10', 600000, 100, 1000000), 'too fast')
check('four samples a symbol is the floor: 250k baud at 1 MS/s is fine',
      len(T.fsk_iq('1010', 250000, 1000, 1000000)) == 16, len(T.fsk_iq('1010', 250000, 1000, 1000000)))
refuses('...and 334k baud at 1 MS/s (3 samples) is not',
        lambda: T.fsk_iq('1010', 334000, 1000, 1000000), 'samples a symbol')
refuses('a negative deviation is refused', lambda: T.fsk_iq('10', 1000, -5, 100000), 'must be positive')

# ===========================================================================
# AFSK (Bell 202) - audio, for APRS and KISS
# ===========================================================================
a = T.afsk_audio('1' * 400, rate=48000)
check('a mark bit is the 1200 Hz tone', abs(peak_hz_real(a, 48000) - 1200) < 25, peak_hz_real(a, 48000))
a = T.afsk_audio('0' * 400, rate=48000)
check('a space bit is the 2200 Hz tone', abs(peak_hz_real(a, 48000) - 2200) < 25, peak_hz_real(a, 48000))
a = T.afsk_audio('1010', rate=48000)
check('the audio is the right length at 1200 baud', len(a) == 4 * 40, len(a))
d = np.diff(T.afsk_audio('10' * 30, rate=48000))
check('the tones join without a click (phase-continuous)', float(np.max(np.abs(d))) < 0.5,
      float(np.max(np.abs(d))))
check('it really is audio, not RF', a.dtype == np.float32 and np.abs(a).max() <= 1.001, a.dtype)
refuses('AFSK with junk bits is refused', lambda: T.afsk_audio('1x0'), '0s and 1s')

# ===========================================================================
# FM - where Soundboard, Microphone, SSTV and APRS all end up
# ===========================================================================
tone = np.sin(2 * np.pi * 1000 * np.arange(48000) / 48000.0).astype(np.float32)
x = T.fm_iq(tone, 48000, rate=480000, dev_hz=5000)
inst = np.diff(np.unwrap(np.angle(x))) * 480000 / (2 * np.pi)
check('FM swings to the deviation asked for and no further',
      abs(float(np.max(inst)) - 5000) < 400 and abs(float(np.min(inst)) + 5000) < 400,
      (float(np.min(inst)), float(np.max(inst))))
check('...and is resampled to the radio rate', len(x) == 480000, len(x))
check('amplitude is constant, as FM should be', float(np.ptp(np.abs(x))) < 1e-5)
quiet = (tone * 0.1).astype(np.float32)
xq = T.fm_iq(quiet, 48000, rate=480000, dev_hz=5000)
iq2 = np.diff(np.unwrap(np.angle(xq))) * 480000 / (2 * np.pi)
check('quiet audio is normalised, so the deviation is still what was asked for',
      abs(float(np.max(iq2)) - 5000) < 400, float(np.max(iq2)))
check('an AFSK frame survives the whole APRS chain (bits -> audio -> FM)',
      len(T.fm_iq(T.afsk_audio('10110010', rate=48000), 48000, rate=240000, dev_hz=3000)) == 240000 // 150,
      len(T.fm_iq(T.afsk_audio('10110010', rate=48000), 48000, rate=240000, dev_hz=3000)))
refuses('FM with no audio is refused', lambda: T.fm_iq(np.array([]), 48000), 'no audio')

# ===========================================================================
# I/Q replay, from the recordings the Rec tab already makes
# ===========================================================================
d = tempfile.mkdtemp(prefix='iq-')
try:
    p = os.path.join(d, 'baseband_433920000Hz_20261201_000000.wav')
    n = 2000
    i = (np.cos(2 * np.pi * 0.01 * np.arange(n)) * 20000).astype('<i2')
    q = (np.sin(2 * np.pi * 0.01 * np.arange(n)) * 20000).astype('<i2')
    inter = np.empty(n * 2, dtype='<i2')
    inter[0::2], inter[1::2] = i, q
    with wave.open(p, 'wb') as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(250000)
        w.writeframes(inter.tobytes())
    x, rate = T.iq_from_wav(p)
    check('an SDR++-format I/Q recording loads', len(x) == n and rate == 250000, (len(x), rate))
    check('...as complex samples in range', x.dtype == np.complex64 and np.abs(x).max() < 1.01, x.dtype)
    check('...with I and Q the right way round (a positive tone stays positive)',
          peak_hz(x, 250000) > 0, peak_hz(x, 250000))
    x2, _ = T.iq_from_wav(p, max_secs=0.004)
    check('a long recording can be cut short', len(x2) == 1000, len(x2))

    mono = os.path.join(d, 'mono.wav')
    with wave.open(mono, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(48000)
        w.writeframes(struct.pack('<100h', *([0] * 100)))
    refuses('a mono recording is refused - that is sound, not I/Q',
            lambda: T.iq_from_wav(mono), 'two channels')
    refuses('a missing file is refused', lambda: T.iq_from_wav(os.path.join(d, 'nope.wav')), 'could not be opened')
finally:
    import shutil
    shutil.rmtree(d, ignore_errors=True)

# ===========================================================================
# everything still goes through the rails
# ===========================================================================
check('no transmit radio, so nothing here can actually go out', T.tx_devices() == [])
refuses('a CW burst still obeys the band guard',
        lambda: T.send(T.cw_iq('TEST', 20, 100000), 121.5), 'not a band')
r = T.send(T.cw_iq('TEST', 20, 100000), 144.39, rate=100000, dry_run=True, kind='cw', detail='TEST at 20 wpm')
check('a CW burst on 2 m is allowed now the ham bands are in', r['dry_run'] and r['mhz'] == 144.39, r)
check('...and the band is named for the log', T.band_of(144.39) == 'amateur 2 m', T.band_of(144.39))

print('\nALL PASS' if ok else '\nSOME FAILED')
sys.exit(0 if ok else 1)
