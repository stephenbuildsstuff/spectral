# SPDX-License-Identifier: GPL-3.0-or-later
"""vorrx: the bearing from a VOR station, worked out from the receiver's own AM sound.

A VOR beacon (108-117.95 MHz, AM) carries two 30 Hz tones that a receiver compares:

  * the **variable** 30 Hz, which is the amplitude of the signal rising and falling as the station's pattern
    rotates - so its phase depends on where you are standing;
  * the **reference** 30 Hz, which is frequency modulation (+/-480 Hz) of a 9960 Hz subcarrier, the same for
    everyone.

The angle between them is the radial: the magnetic bearing FROM the station TO the receiver. That is the whole
measurement, and it is why a VOR needs no reply from the aircraft.

This reads the receiver's sound (48 kHz, from the same tap the Morse decoder uses), so it needs no radio of its
own, and it is receive-only: a VOR is an aviation navigation beacon and nothing here transmits anything at all.

What it needs to work, stated plainly on screen as well as here:

  * the receiver in **AM** with a **wide** filter. The subcarrier sits at 9960 Hz, so a filter narrower than
    about 22 kHz removes the reference tone and no bearing can be worked out at all. The screen says when the
    reference is missing rather than showing a bearing it cannot justify.
  * about a second of sound a reading: 30 Hz needs that long to measure a phase properly.

The bearing is MAGNETIC, as published on charts, because the station's pattern is aligned to magnetic north -
this does not correct for anything, it just reports the angle it measures.

A VOR also identifies itself in Morse at 1020 Hz every ten seconds or so; `cwrx` can read that from the same
sound with its note set to 1020 Hz, which is how the station's callsign is confirmed.
"""
import collections
import math
import time

RATE = 48000
BLOCK_SECS = 1.0              # 30 Hz needs about a second to measure a phase
SUBCARRIER = 9960.0
DEVIATION = 480.0
SUB_HALFBAND = 1400.0         # the subcarrier plus its sidebands: 9960 +/- (480 + 30 x a few)
TONE = 30.0
IDENT_TONE = 1020.0
MIN_VAR_DB = -60.0            # below this there is no 30 Hz variable worth a phase
MIN_REF_RATIO = 4.0           # the recovered reference must stand this far above the block's own noise
HIST = 30                     # bearings kept, for a steadiness reading


class Refused(Exception):
    """Not enough signal, or not enough sound, to say anything. No bearing is invented."""


def _np():
    try:
        import numpy as np
    except ImportError:
        raise Refused('numpy is not on this kit, so the bearing cannot be worked out')
    return np


def _phase_at(x, hz, rate):
    """(amplitude, phase in radians) of one frequency in a block - a single-bin DFT."""
    np = _np()
    n = len(x)
    t = np.arange(n) / float(rate)
    e = np.exp(-2j * math.pi * hz * t)
    c = np.dot(np.asarray(x, dtype='f8'), e) * 2.0 / max(1, n)
    return float(abs(c)), float(np.angle(c))


def _bandpass(x, lo, hi, rate):
    """Keep lo..hi Hz of a block, by zeroing the rest of its spectrum. Blunt, and fine for a whole block."""
    np = _np()
    X = np.fft.rfft(np.asarray(x, dtype='f8'))
    f = np.fft.rfftfreq(len(x), 1.0 / rate)
    X[(f < lo) | (f > hi)] = 0
    return np.fft.irfft(X, n=len(x))


def _fm_demod(x, rate, centre):
    """Frequency against time of a band already isolated around `centre`, in Hz of offset.

    The analytic signal of a real band is built from its own spectrum (the negative frequencies dropped), then
    mixed down to zero and differenced in phase - which is FM demodulation, done on a whole block at once.
    """
    np = _np()
    n = len(x)
    X = np.fft.fft(np.asarray(x, dtype='f8'))
    X[n // 2:] = 0                                   # drop the negative half: the analytic signal
    a = np.fft.ifft(X) * 2.0
    t = np.arange(n) / float(rate)
    a = a * np.exp(-2j * math.pi * centre * t)       # down to baseband
    ph = np.unwrap(np.angle(a))
    return np.diff(ph) * rate / (2 * math.pi)        # radians a sample -> Hz


def bearing_from_audio(audio, rate=RATE):
    """The radial (degrees magnetic FROM the station) in one block of AM audio, with what it was measured from.

    Raises Refused when the signal does not support a bearing - a narrow filter that has cut the subcarrier, or
    no 30 Hz variable at all.
    """
    np = _np()
    x = np.asarray(audio, dtype='f8')
    if len(x) < int(rate * 0.5):
        raise Refused('not enough sound yet')
    x = x - x.mean()
    rms = float(np.sqrt((x * x).mean()))
    var_amp, var_ph = _phase_at(_bandpass(x, 20, 40, rate), TONE, rate)
    var_db = 20 * math.log10(max(var_amp, 1e-9))
    if var_db < MIN_VAR_DB:
        raise Refused('no 30 Hz variable tone: is the receiver in AM and on the station?')
    sub = _bandpass(x, SUBCARRIER - SUB_HALFBAND, SUBCARRIER + SUB_HALFBAND, rate)
    sub_rms = float(np.sqrt((sub * sub).mean()))
    if sub_rms <= 0 or rms <= 0 or sub_rms / rms < 0.01:
        raise Refused('no 9960 Hz subcarrier: widen the receiver filter (the reference tone lives up there)')
    dev = _fm_demod(sub, rate, SUBCARRIER)
    ref_amp, ref_ph = _phase_at(dev, TONE, rate)
    noise = float(np.sqrt(((dev - dev.mean()) ** 2).mean()))
    if ref_amp * MIN_REF_RATIO < noise:
        raise Refused('the 9960 Hz subcarrier is there but its 30 Hz reference is too noisy to use')
    radial = math.degrees(var_ph - ref_ph) % 360.0
    return {'radial': round(radial, 1), 'var_db': round(var_db, 1),
            'ref_dev_hz': round(ref_amp, 1), 'sub_frac': round(sub_rms / rms, 3),
            'to': round((radial + 180.0) % 360.0, 1),
            'secs': round(len(x) / float(rate), 2)}


class Decoder:
    """Feed it the receiver's sound; read `.state()` for the bearing and how steady it is."""

    def __init__(self, rate=RATE, block_secs=BLOCK_SECS):
        self.rate = int(rate)
        self.block = int(self.rate * float(block_secs))
        self.buf = []
        self.last = None
        self.err = None
        self.hist = collections.deque(maxlen=HIST)
        self.blocks = 0
        self.t = time.time()

    def feed(self, pcm):
        """16-bit little-endian mono bytes, or numbers already scaled -1..1."""
        if isinstance(pcm, (bytes, bytearray, memoryview)):
            n = len(pcm) - (len(pcm) % 2)
            try:
                import numpy as np
                vals = (np.frombuffer(bytes(pcm[:n]), dtype='<i2') / 32768.0).tolist()
            except ImportError:
                import array
                a = array.array('h')
                a.frombytes(bytes(pcm[:n]))
                vals = [v / 32768.0 for v in a]
        else:
            vals = list(pcm)
        self.buf += vals
        while len(self.buf) >= self.block:
            blk = self.buf[:self.block]
            del self.buf[:self.block]
            self.blocks += 1
            try:
                r = bearing_from_audio(blk, self.rate)
                self.last, self.err = r, None
                self.hist.append(r['radial'])
            except Refused as exc:
                self.err = str(exc)
            self.t = time.time()
        return self.last

    def spread(self):
        """How much the last few readings disagree, in degrees - the honest confidence reading."""
        if len(self.hist) < 3:
            return None
        np = _np()
        a = np.radians(np.asarray(self.hist, dtype='f8'))
        r = abs(complex(float(np.cos(a).mean()), float(np.sin(a).mean())))
        return round(math.degrees(math.sqrt(max(0.0, -2 * math.log(max(r, 1e-9))))), 1)

    def mean(self):
        if not self.hist:
            return None
        np = _np()
        a = np.radians(np.asarray(self.hist, dtype='f8'))
        return round(math.degrees(math.atan2(float(np.sin(a).mean()), float(np.cos(a).mean()))) % 360.0, 1)

    def state(self):
        r = self.last or {}
        return {'radial': r.get('radial'), 'to': r.get('to'), 'mean': self.mean(), 'spread': self.spread(),
                'var_db': r.get('var_db'), 'ref_dev_hz': r.get('ref_dev_hz'), 'sub_frac': r.get('sub_frac'),
                'blocks': self.blocks, 'readings': len(self.hist), 'err': self.err,
                'block_secs': round(self.block / float(self.rate), 2), 't': round(self.t, 2)}


def synth(radial_deg, secs=2.0, rate=RATE, var_depth=0.3, sub_depth=0.3, noise=0.0, ident=None, wpm=10,
          sub_hz=SUBCARRIER, ident_lead=0.6):
    """Build VOR audio for a known radial - the only way to check a bearing decoder honestly.

    This is the audio an AM receiver would produce: a 30 Hz variable tone whose phase carries the radial, plus a
    9960 Hz subcarrier frequency-modulated +/-480 Hz by the 30 Hz reference. `ident` adds the station's 1020 Hz
    Morse callsign, so the ident path can be checked too.
    """
    np = _np()
    n = int(rate * float(secs))
    t = np.arange(n) / float(rate)
    phi = math.radians(float(radial_deg))
    var = var_depth * np.cos(2 * math.pi * TONE * t + phi)
    ref_phase = (DEVIATION / TONE) * np.sin(2 * math.pi * TONE * t)       # FM: integral of the 30 Hz tone
    sub = sub_depth * np.cos(2 * math.pi * sub_hz * t + ref_phase)
    audio = var + sub
    if ident:
        try:
            import txlib
            keying = txlib.morse_keying(str(ident), wpm)
            env = np.zeros(n)
            # The ident starts a moment in, as it does in life: a receiver is tuned, hears the carrier, and the
            # callsign comes round every ten seconds or so. Starting a transmission on the first sample would be
            # testing a decoder against something that never happens.
            i = int(rate * float(ident_lead))
            while i < n:
                for on, s in keying:
                    k = int(round(s * rate))
                    if on and i < n:
                        env[i:min(n, i + k)] = 1.0
                    i += k
                i += int(rate * 1.0)                                      # a second between idents
            # A real ident is keyed with a soft edge, as any keyer is; a hard edge is a click that is not part
            # of the signal, and synthesising one would be testing against something no VOR transmits.
            e = max(1, int(rate * 0.005))
            w = np.hanning(2 * e)
            rise = np.flatnonzero(np.diff(env) > 0)
            fall = np.flatnonzero(np.diff(env) < 0)
            for j in rise:
                env[j:j + e] = np.minimum(env[j:j + e], w[:e])
            for j in fall:
                env[max(0, j + 1 - e):j + 1] = np.minimum(env[max(0, j + 1 - e):j + 1], w[e:][::-1][:e])
            audio = audio + 0.15 * env * np.cos(2 * math.pi * IDENT_TONE * t)
        except Exception:
            pass
    if noise:
        audio = audio + np.random.default_rng(4).normal(0, float(noise), n)
    return np.clip(audio, -1, 1)
