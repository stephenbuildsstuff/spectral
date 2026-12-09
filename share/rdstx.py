# SPDX-License-Identifier: GPL-3.0-or-later
"""rdstx: a made-up FM-broadcast station carrying RDS, for the bench - the 19 kHz pilot and the 57 kHz RDS data,
frequency-modulated onto an 88-108 MHz carrier. 88-108 MHz ONLY, and nothing else on this kit transmits there.

WHAT THIS IS FOR. A tiny unlicensed FM transmitter under 47 CFR 15.239 - the kind sold to play a phone through a
car radio - may carry RDS: the station name and RadioText a car's display shows. This builds that signal, for a
client's own bench or a demonstration, under the Part 15 field-strength limit.

WHERE THE DATA COMES FROM. `rdslib` already builds the RDS groups (0A for the name, 2A for the text, 4A for the
time) and the 57 kHz subcarrier's biphase, differentially-coded, root-raised-cosine waveform "as the RDS
standard's transmitter" - it exists to drive `rdslib`'s own receiver in the decode tests. This module adds only
the FM MULTIPLEX around it: the 19 kHz stereo pilot, the 57 kHz subcarrier locked to three times the pilot, an
optional mono tone, and the frequency modulation. So the data path is `rdslib`'s, checked by `rdslib`'s own
decoder reading the whole thing back after it is FM-demodulated - the strong check, the same program that reads
real stations.

THE POWER CEILING, SAID HONESTLY. 47 CFR 15.239 permits unlicensed operation in 88-108 MHz at a field strength of
at most 250 microvolts per metre at 3 metres. Field strength depends on the antenna and the transmitter's output,
and the LimeSDR Micro's output is NOT calibrated - so this module CANNOT guarantee the limit in software, and does
not pretend to. What it does: a hard gain ceiling far below the general one (MAX_GAIN_DB here is 10, txlib's is
40), a default of the bottom of the range, and the 15.239 figure on the screen with the plain statement that
staying within it is the operator's responsibility - a dummy load or a very short antenna on a bench, and a
field-strength meter if it matters. The screen says all of this before anything is built.

THE BAND. 88-108 MHz is otherwise refused by this kit's transmit guard, on purpose, so a mistyped frequency
cannot land in the aviation band just above it. This module has its own check (`check_fm_band`) and txlib.send is
told to use it for THIS send only (stephenbuildsstuff's choice, 3 Dec 2026: the FM band opens for RDS, not for the generic
tone/OOK paths). Nothing adjacent opens.

Nothing is transmitted: there is no transmit-capable radio on this kit until the LimeSDR Micro is fitted. A send
refuses and says so; a check builds the samples and reads them back without a radio.
"""
import rdslib
import txlib

Refused = txlib.Refused

FM_LO, FM_HI = 88.0, 108.0            # the FM broadcast band; this module only, not the shared band guard
CARRIER_LO, CARRIER_HI = 88.1, 107.9  # the first and last carriers: a channel in from each edge (see check_fm_band)
RATE = 400000                        # the SDR rate: above Carson's ~270 kHz for 75 kHz dev + a 59 kHz multiplex
PILOT_HZ = 19000.0
RDS_HZ = 57000.0                     # three times the pilot, phase-locked
MAX_DEV = 75000.0                    # FM broadcast peak deviation
PILOT_DEV = 6750.0                   # 9% injection, the broadcast norm
RDS_DEV = 2000.0                     # 2.7% injection (the RDS standard allows 1.0-7.5 kHz; 2 kHz is typical)
TONE_DEV = 15000.0                   # a mono test tone, when one is asked for: modest, well inside what is left
MAX_GAIN_DB = 10                     # far below txlib's 40: see the power note above
DEFAULT_SECS = 6.0                   # a bench burst; a real station repeats. Capped by txlib's HARD_MAX_SECS
MAX_SECS = min(20.0, txlib.HARD_MAX_SECS)

# 47 CFR 15.239, for the screen.
RULE = ('47 CFR 15.239: unlicensed FM (88-108 MHz) may put at most 250 microvolts per metre at 3 metres. '
        'The field strength depends on the antenna and the radio\'s output, and the Lime\'s output is not '
        'calibrated, so this cannot be guaranteed here - keep within it yourself (a dummy load or a tiny '
        'antenna on a bench; a field-strength meter if it matters). The gain is capped at %d dB.' % MAX_GAIN_DB)


def check_fm_band(mhz):
    """The requested frequency if it is in the FM broadcast band, else Refused. Returns the float, as check_band."""
    try:
        mhz = float(mhz)
    except (TypeError, ValueError):
        raise Refused('that is not a frequency')
    # The CARRIER has to sit a channel in from each edge: this signal is about 270 kHz wide, so a carrier on
    # exactly 108.0 would reach 108.13 - into the aviation band this check exists to keep clear. Broadcast
    # channels run 88.1 to 107.9 for the same reason.
    if not CARRIER_LO - 1e-9 <= mhz <= CARRIER_HI + 1e-9:
        raise Refused('%.2f MHz is not an FM broadcast channel. RDS transmits on %.1f to %.1f MHz only (the 88-108 '
                      'MHz band of 47 CFR 15.239, a channel in from each edge); this is the one band this kit '
                      'transmits in outside the ISM centres and the amateur allocations, and it opens for RDS '
                      'alone.' % (mhz, CARRIER_LO, CARRIER_HI))
    return mhz


def check_gain(db):
    """The RDS gain ceiling (10 dB), lower than txlib's. The default (None/'') is the bottom of the range."""
    if db in (None, '', 'default'):
        return 0
    try:
        db = float(db)
    except (TypeError, ValueError):
        raise Refused('that is not a gain in dB')
    if not 0 <= db <= MAX_GAIN_DB:
        raise Refused('for RDS the gain is 0 to %d dB (well below the general ceiling, for the power limit)' % MAX_GAIN_DB)
    return db


def check_secs(secs):
    try:
        secs = float(secs)
    except (TypeError, ValueError):
        raise Refused('that is not a length of time')
    if secs <= 0:
        raise Refused('a run needs a positive length')
    return min(MAX_SECS, secs)


def _clean(s, n):
    """Text to the RDS character set's reach, trimmed to n: the encoder keeps only what it can send."""
    return rdslib.text_bytes(str(s or ''))[:n]


def groups(pi, ps, rt, pty=0, tp=False, ct=None):
    """The station's groups, via rdslib. pi is 16 bits; ps up to 8 chars; rt up to 64."""
    try:
        pi = int(pi)
    except (TypeError, ValueError):
        raise Refused('the PI code is a 16-bit number (hex like 0x1234, or a call sign is not converted here)')
    if not 0 <= pi <= 0xFFFF:
        raise Refused('the PI code is 16 bits: 0 to 0xFFFF')
    if pty is None or not 0 <= int(pty) <= 31:
        raise Refused('the programme type is 0 to 31')
    ps = str(ps or '')[:8]
    rt = str(rt or '')[:64]
    if not ps.strip():
        raise Refused('give the station a name (up to 8 characters)')
    return rdslib.groups_for(pi, ps, rt, pty=int(pty), tp=bool(tp), ct=ct)


def mpx(gs, secs=DEFAULT_SECS, rate=RATE, tone_hz=None):
    """The FM multiplex as an instantaneous-frequency array in Hz: pilot + 57 kHz RDS (+ an optional mono tone).

    The RDS envelope is rdslib's own (biphase, differential, RRC). It is tiled to the length asked for; the pilot
    and the 57 kHz carrier are generated continuously across the whole length and the carrier is exactly three
    times the pilot's phase, so it is phase-locked. The array's values are deviations in Hz; the peak is checked
    against the 75 kHz broadcast limit before it is returned.
    """
    np = txlib._np()
    secs = check_secs(secs)
    n = int(round(secs * rate))
    txlib.check_size(n, 'the RDS multiplex')
    env1 = rdslib.baseband(gs, rate)                       # one cycle of the 57 kHz envelope, peak 1
    if env1.size == 0:
        raise Refused('the station has no data to send')
    reps = int(np.ceil(n / env1.size))
    env = np.tile(env1, reps)[:n].astype(np.float64)
    t = np.arange(n, dtype=np.float64) / rate
    phase_p = 2 * np.pi * PILOT_HZ * t
    f = PILOT_DEV * np.cos(phase_p) + RDS_DEV * env * np.cos(3 * phase_p)
    if tone_hz:
        f = f + TONE_DEV * np.sin(2 * np.pi * float(tone_hz) * t)
    peak = float(np.max(np.abs(f)))
    if peak > MAX_DEV:
        raise Refused('the multiplex would deviate %.0f kHz, over the %.0f kHz broadcast limit' % (peak / 1e3, MAX_DEV / 1e3))
    return f


def iq(gs, mhz, secs=DEFAULT_SECS, rate=RATE, tone_hz=None, amp=0.9):
    """The FM station as complex samples at `rate`: the multiplex, frequency-modulated. The carrier is the radio's
    own centre, so this is the baseband FM signal."""
    np = txlib._np()
    f = mpx(gs, secs=secs, rate=rate, tone_hz=tone_hz)
    phase = np.cumsum(2 * np.pi * f / rate)
    return (amp * np.exp(1j * phase)).astype(np.complex64)


def _lp_decimate(x, rate, cutoff, out_rate):
    """Low-pass to `cutoff` and decimate to about `out_rate`, numpy only (no scipy on the kit). Returns (y, fs)."""
    np = txlib._np()
    dec = max(1, int(round(rate / out_rate)))
    ntaps = 201
    t = np.arange(ntaps) - (ntaps - 1) / 2.0
    h = (np.sinc(2 * cutoff / rate * t) * np.hamming(ntaps)).astype(np.float64)
    h /= h.sum()
    y = np.convolve(x, h, mode='same')
    return y[::dec], rate / dec


def _decode(samples, rate):
    """FM-demodulate, bring the 57 kHz subcarrier to baseband, and read it with rdslib's receiver - the same
    program that reads real stations. Returns its snapshot (pi, ps, rt, pty, ...)."""
    np = txlib._np()
    d = np.angle(samples[1:] * np.conj(samples[:-1])) * rate / (2 * np.pi)   # the discriminator: the multiplex
    n = np.arange(len(d))
    bb = d * np.exp(-1j * 2 * np.pi * RDS_HZ * n / rate)
    bbf, fs = _lp_decimate(bb.astype(np.complex64), rate, 2400.0, 16000.0)
    dec = rdslib.Decoder()
    dec.skip_until = 0
    dec.set_rate(fs)
    step = int(fs * 0.1)
    for i in range(0, len(bbf), max(1, step)):
        dec.feed_iq(bbf[i:i + step].astype(np.complex64))
    return dec.snapshot()


def check(pi, ps, rt, pty=0, tp=False, mhz=98.1, tone_hz=None, secs=4.0):
    """Build the station and read it back with rdslib's receiver, without a radio: the 'check it by decoding it'
    for RDS. Returns what the receiver read, and whether the name, text and PI came back as built."""
    mhz = check_fm_band(mhz)
    gs = groups(pi, ps, rt, pty=pty, tp=tp)
    samples = iq(gs, mhz, secs=check_secs(secs), tone_hz=tone_hz)
    read = _decode(samples, RATE)
    want_ps = str(ps)[:8].strip()
    want_rt = str(rt)[:64]
    rp = read.get('pi')                                   # rdslib reports PI as a hex string ('2ABC')
    try:
        rp = int(str(rp), 16) if rp is not None else None
    except ValueError:
        rp = None
    match = (rp == int(pi) and (read.get('ps') or '').strip() == want_ps
             and (read.get('rt') or '').rstrip() == want_rt.rstrip())
    return {'match': bool(match), 'read': {k: read.get(k) for k in ('pi', 'call', 'ps', 'rt', 'ptyn', 'pty', 'tp',
                                                                     'groups', 'q')},
            'want': {'pi': int(pi), 'ps': want_ps, 'rt': want_rt, 'pty': int(pty)}, 'mhz': mhz, 'secs': secs}


def plan(pi, ps, rt, pty=0, tp=False, mhz=98.1, tone_hz=None, secs=DEFAULT_SECS):
    """The sums and the station, for the screen. Builds nothing and sends nothing."""
    mhz = check_fm_band(mhz)
    gs = groups(pi, ps, rt, pty=pty, tp=tp)
    secs = check_secs(secs)
    cycle = len(gs) * 104 / rdslib.BITRATE
    words = ('A made-up station on %.2f MHz: PI %04X, name %r, %d group%s a cycle (%.1f s), repeated for %.0f s. '
             'Pilot %.1f kHz at %.1f%% and RDS at 57 kHz at %.1f%% injection.%s'
             % (mhz, int(pi), ps.strip(), len(gs), '' if len(gs) == 1 else 's', cycle, secs,
                PILOT_HZ / 1e3, 100 * PILOT_DEV / MAX_DEV, 100 * RDS_DEV / MAX_DEV,
                ' A 1 kHz test tone is mixed in.' if tone_hz else ' No audio (a silent carrier with RDS).'))
    return {'mhz': mhz, 'pi': int(pi), 'ps': ps.strip(), 'rt': rt, 'pty': int(pty), 'tp': bool(tp),
            'ptyn': rdslib.PTY[int(pty)] if 0 <= int(pty) < len(rdslib.PTY) else '', 'groups': len(gs),
            'cycle_s': round(cycle, 2), 'secs': secs, 'rate': RATE, 'tone_hz': tone_hz,
            'pilot_pct': round(100 * PILOT_DEV / MAX_DEV, 1), 'rds_pct': round(100 * RDS_DEV / MAX_DEV, 1),
            'max_gain_db': MAX_GAIN_DB, 'rule': RULE, 'words': words}


def send(pi, ps, rt, pty=0, tp=False, mhz=98.1, tone_hz=None, secs=DEFAULT_SECS, gain=None, dry_run=False):
    """Put the station on the air (or a dry run). Every txlib rail applies; the band gate is this module's own,
    so only RDS reaches the FM band. There is no transmit-capable radio yet, so a real send refuses and says so."""
    mhz = check_fm_band(mhz)
    gain = check_gain(gain)
    gs = groups(pi, ps, rt, pty=pty, tp=tp)
    samples = iq(gs, mhz, secs=secs, tone_hz=tone_hz)
    detail = 'RDS %04X %r pty %d %.2f MHz%s' % (int(pi), ps.strip(), int(pty), mhz, ' + tone' if tone_hz else '')
    return txlib.send(samples, mhz, rate=RATE, gain=gain, kind='rds', detail=detail, dry_run=dry_run,
                      band_ok=check_fm_band)
