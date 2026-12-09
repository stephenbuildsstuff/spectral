# SPDX-License-Identifier: GPL-3.0-or-later
"""tetra: reading a TETRA downlink out of a recording. RECEIVE ONLY, and network metadata rather than voice.

WHAT THIS IS AND WHY IT WAS STUCK. TETRA is the European trunked radio standard. The Spectral Index has had
it in "not built yet" since job 397, with a note that said exactly where it stalled: tetra-kit, the current
standalone decoder, is not standalone - its first stage is a GNU RADIO flowgraph that turns pi/4 DQPSK into
bits. The GNU Radio runtime is on the kit, but python3 cannot import gnuradio, and installing gnuradio-dev
would REMOVE two packages, which our own apt rule refuses.

WHAT CHANGED. Nothing about GNU Radio - it is simply not needed. Two findings:

  * tetra-kit's DECODER builds with g++ and zlib and nothing else. It has no GNU Radio in it at all. On the
    kit that is one clean package (rapidjson-dev: 0 upgraded, 1 newly installed, 0 to remove) and a build.
  * the flowgraph's job - pi/4 DQPSK to bits - is this module. The physical layer is published (ETSI
    EN 300 392-2) and it is a few hundred lines, so there was never a reason to carry a GNU Radio
    dependency for it.

HOW THE BITS ARE DECIDED, and this is the one thing that had to be measured rather than taken on trust. The
ETSI document's own text could not be retrieved here - the fetch returns its table of contents and no more -
so the mapping from a phase step to a pair of bits was MEASURED off osmo-tetra's own float_to_bits, used as
a black box: its documented input is one float per symbol, the phase step in units of pi/4, and its output is
one byte per bit. Asked the four steps, it answers:

       +pi/4 -> 0 0        +3pi/4 -> 0 1        -pi/4 -> 1 0        -3pi/4 -> 1 1

so the first bit is the sign of the step and the second is whether it is the big one. That is the job 402
lesson applied again: do not pick a published table and hope when a decoder somebody else wrote can be asked.

HOW IT RECOVERS THE SYMBOLS, with no training sequence and no idea what the data is. Every pi/4 DQPSK step
is an ODD multiple of pi/4, so four times the step lands on pi for all four of them. Sample at the right
instants and exp(4j*dphi) points the same way every symbol, so the MAGNITUDE of its mean is near 1; sample
between them and it scatters. Maximising that magnitude is the whole timing recovery. Being a magnitude, it
is blind to a constant frequency error - which matters, because the first version of this used the
projection onto -1 instead, and then a channel 1.5 kHz off centre broke the TIMING rather than the slicing
and nothing worked at all. The frequency error is then read off the direction that same mean points, and
removed; that is good for about +/- 2 kHz by itself, so a coarse estimate off the spectrum goes first and
finds the channel anywhere in the recorded band.

HOW IT IS CHECKED - three ways, against two implementations we did not write:

  * osmo-tetra's own burst builder makes valid downlink bursts (training sequences in the right places,
    510 bits a timeslot). Modulated here and demodulated here, 203,966 bits came back IDENTICAL - every bit
    of 400 bursts, at 72 kS/s, 250 kS/s, 1 MS/s and 2.048 MS/s, and with the channel put anywhere from the
    middle to 420 kHz off centre in a 1 MS/s recording.
  * tetra-kit's DECODER - a different project again - reads the same timeslots out of our recovered bits as
    out of the original bursts: 279 against 280, the one missing being the first burst, which the matched
    filter clips by nine symbols.
  * our own slicer gives bit-for-bit the same answer as osmo-tetra's float_to_bits when both are fed our
    measured phase steps.

What it survives, measured on 15,000 bits a point: no errors at all at 12 dB in the 25 kHz channel, 97.8 %
of bits right at 8 dB, 95 % at 6 dB; any frequency error, once found; and a sample clock out by 100 ppm.

WHAT IS NOT PROVEN, said plainly. This has never seen a real TETRA signal. There is no TETRA in the United
States to record - the 380-400 MHz band is military there and public safety uses P25 - and no public I/Q
recording of one could be found. So the whole chain is proven against other implementations and against
bursts built by one of them, which is a real check but not the same as real traffic. Until somebody feeds it
a genuine capture, that is the honest statement, and the screen says so too.

RECEIVE ONLY. There is no modulator in this module - not a sample builder, not a send path, nothing that
imports txlib. TETRA transmit would be a public-system imitator, which is on the not-built list with GPS
Sim and P25 TX, and the test asserts the absence. The burst modulator used to check the receiver lives in
test/tetra/ and never goes near the kit. Voice is out too, by the scope set long before this: what the
decoder reports here is network and control metadata - which timeslot, which frame, the MAC headers - and
tetra-kit's recorder, the part that reassembles speech into audio files, is deliberately not built.
"""
import os
import sys
import re
import subprocess
import tempfile
if os.path.dirname(os.path.realpath(__file__)) not in sys.path:     # loaded by its path (a test): its folder too
    sys.path.append(os.path.dirname(os.path.realpath(__file__)))
import digiconf  # noqa: E402  (where this install is, and whose desktop it serves)


class Refused(Exception):
    """Something this module will not do, with the reason in the message."""


def _np():
    try:
        import numpy as np
    except ImportError:
        raise Refused('numpy is not on this kit, so a recording cannot be read')
    return np


# -------------------------------------------------------------------------------------------- the format
SYM_RATE = 18000.0                 # symbols a second
BITS_PER_SYMBOL = 2
BIT_RATE = SYM_RATE * BITS_PER_SYMBOL
CHANNEL_HZ = 25000.0               # the TETRA channel spacing
ROLLOFF = 0.35                     # the root-raised-cosine the receiver matches to
BURST_BITS = 510                   # one timeslot: 255 symbols
SLOTS_PER_FRAME = 4
WORK_SPS = 8                       # samples a symbol the demodulator works at, after resampling
WORK_RATE = SYM_RATE * WORK_SPS
MAX_SECS = 180.0
MAX_BITS = 40 * 10 ** 6            # a bits file this big is already twenty minutes of downlink
DECODER = digiconf.helper('tetra-decoder', 'bin')      # built from source, not part of Spectral

# the measured mapping: phase step in units of pi/4 -> the pair of bits
STEPS = {(0, 0): 1, (0, 1): 3, (1, 0): -1, (1, 1): -3}
BITS_OF_STEP = {v: k for k, v in STEPS.items()}
IDEAL = (-3, -1, 1, 3)


# --------------------------------------------------------------------------------------- finding the channel
def find_channel(x, rate, bw=CHANNEL_HZ, limit=None):
    """Where the 25 kHz channel sits, in Hz from the middle of the recording.

    The kit records a whole band, so the signal is rarely in the centre. The widest window of spectrum worth
    the same 25 kHz is the channel; its middle is the offset to remove.
    """
    np = _np()
    n = min(len(x), 1 << 18)
    if n < 1024:
        return 0.0
    sp = np.abs(np.fft.fftshift(np.fft.fft(x[:n]))) ** 2
    f = np.fft.fftshift(np.fft.fftfreq(n, 1.0 / float(rate)))
    half = max(1, int(bw / 2.0 / (float(rate) / n)))
    power = np.convolve(sp, np.ones(2 * half + 1), mode='same')
    keep = np.abs(f) <= (limit if limit else float(rate) / 2.0)
    return float(f[int(np.argmax(np.where(keep, power, -np.inf)))])


def _rrc(rolloff, span, sps):
    """Root raised cosine, `span` symbols either side, at `sps` samples a symbol."""
    np = _np()
    n = int(round(span * sps))
    t = np.arange(-n, n + 1) / float(sps)
    b = float(rolloff)
    h = np.empty_like(t)
    for i, x in enumerate(t):
        if abs(x) < 1e-12:
            h[i] = 1.0 - b + 4.0 * b / np.pi
        elif b > 0 and abs(abs(x) - 1.0 / (4.0 * b)) < 1e-9:
            h[i] = (b / np.sqrt(2.0)) * ((1 + 2 / np.pi) * np.sin(np.pi / (4 * b))
                                         - (1 - 2 / np.pi) * np.cos(np.pi / (4 * b)))
        else:
            h[i] = ((np.sin(np.pi * x * (1 - b)) + 4 * b * x * np.cos(np.pi * x * (1 + b)))
                    / (np.pi * x * (1 - (4 * b * x) ** 2)))
    return h / np.sqrt(np.sum(h ** 2))


def _fast_len(n):
    """The next length at or above n whose only prime factors are 2, 3 and 5."""
    n = int(n)
    best = None
    p2 = 1
    while p2 < n * 2 + 2:
        p3 = p2
        while p3 < n * 2 + 2:
            p5 = p3
            while p5 < n * 2 + 2:
                if p5 >= n and (best is None or p5 < best):
                    best = p5
                p5 *= 5
            p3 *= 3
        p2 *= 2
    return best or n


def _rrc_response(freqs, rolloff=ROLLOFF):
    """The root-raised-cosine the receiver matches to, as a frequency response."""
    np = _np()
    b = float(rolloff)
    t = 1.0 / SYM_RATE
    a = np.abs(np.asarray(freqs, dtype=float))
    flat = (1.0 - b) / (2.0 * t)
    edge = (1.0 + b) / (2.0 * t)
    h = np.zeros_like(a)
    h[a <= flat] = 1.0
    mid = (a > flat) & (a <= edge)
    if b > 0:
        h[mid] = np.sqrt(0.5 * (1.0 + np.cos(np.pi * t / b * (a[mid] - flat))))
    return h


def _to_work_rate(x, rate, offset_hz, rolloff=ROLLOFF):
    """Shift the channel to the middle, match-filter it and bring it to 144 kS/s - all in one transform.

    Resampling, band-limiting and the matched filter are the same operation here: multiply the spectrum by
    the root-raised-cosine and inverse transform a shorter block. The first version did the resampling here
    and the matched filter as a time-domain convolution afterwards, which for three minutes at a megasample
    a second is three thousand million multiply-adds - minutes of work on this kit for nothing. Done in the
    frequency domain it is free, and zero-phase into the bargain, so no group delay to account for.
    """
    np = _np()
    n = len(x)
    if n < 64:
        return np.zeros(0, dtype=complex), 0
    # Transform at a length that factors into 2s, 3s and 5s. numpy falls back to a much slower algorithm for
    # an awkward length, and a chunk of a recording is whatever length it happens to be: 5,666,668 samples
    # took 2.4 seconds this way and 0.2 padded, which is the difference between a readable recording and a
    # kit that looks hung. The zeros at the end make a few junk symbols, which the margin and the splice
    # already deal with.
    n_orig = n
    fast = _fast_len(n)
    if fast > n:
        x = np.concatenate([x, np.zeros(fast - n, dtype=x.dtype)])
        n = fast
    f = np.fft.fft(x)
    # shift the channel to zero by rolling the spectrum
    shift = int(round(float(offset_hz) / (float(rate) / n)))
    f = np.roll(f, -shift)
    m = max(64, int(round(n * WORK_RATE / float(rate))))
    half = m // 2
    g = np.zeros(m, dtype=complex)
    g[:half] = f[:half]
    g[m - half:] = f[n - half:]
    g *= _rrc_response(np.fft.fftfreq(m, 1.0 / WORK_RATE), rolloff)
    # how much of the result is real signal rather than the zeros added above: the caller must not read
    # symbols out of the padding, or the tail of every chunk is junk and nothing splices onto it
    valid = int(round(n_orig * WORK_RATE / float(rate)))
    return np.fft.ifft(g) * (float(m) / n), min(valid, m)


# ------------------------------------------------------------------------------------------ demodulating
def demod(x, rate, offset_hz=None, rolloff=ROLLOFF, span=8, block=400):
    """Complex baseband in, one byte per bit out, plus the phase steps and what was measured along the way."""
    np = _np()
    x = np.asarray(x)
    off = find_channel(x, rate) if offset_hz is None else float(offset_hz)
    y, valid = _to_work_rate(x, rate, off, rolloff)
    sps = float(WORK_SPS)
    # span is a MARGIN now, not a filter length: the matched filter went into the transform above, so what
    # is skipped at each end is the wrap-around a block transform leaves, not a group delay. `valid` keeps
    # the reading inside the real signal and out of the zeros the transform was padded with.
    n = int((min(len(y), valid) - 2 * span * sps) / sps)
    empty = (np.zeros(0, dtype=np.uint8), np.zeros(0),
             {'offset_hz': off, 'residual_hz': 0.0, 'symbols': 0, 'timing': 0.0})
    if n < 8:
        return empty

    def grab(t0, count):
        idx = t0 + np.arange(count) * sps
        i0 = np.floor(idx).astype(np.int64)
        frac = idx - i0
        i0 = np.clip(i0, 0, len(y) - 2)
        return y[i0] * (1 - frac) + y[i0 + 1] * frac

    def tightness(t0, count):
        """How tightly four times the phase step clusters. 1 is perfect, 0 is nothing there."""
        z = grab(t0, count)
        d = np.angle(z[1:] * np.conj(z[:-1]))
        return float(np.abs(np.mean(np.exp(4j * d))))

    start = span * sps
    best, t0 = None, start
    for k in range(32):
        frac = k / 32.0
        s = tightness(start + frac * sps, min(600, n - 1))
        if best is None or s > best:
            best, t0 = s, start + frac * sps
    out, steps, biases, done, got = [], [], [], 0, 0
    while done + 2 < n:
        count = min(int(block), n - done - 1)
        t0 = max((t0 + d * sps / 64.0 for d in (-3, -2, -1, 0, 1, 2, 3)),
                 key=lambda t: tightness(t, min(count, 300)))
        z = grab(t0, count + 1)
        raw = np.angle(z[1:] * np.conj(z[:-1]))
        bias = float(np.angle(-np.mean(np.exp(4j * raw))) / 4.0) if len(raw) > 20 else 0.0
        biases.append(bias)
        v = (raw - bias) / (np.pi / 4.0)
        # Slice the whole block at once. A megasample recording is three million symbols, and deciding them
        # one at a time in Python is minutes of work on this kit for no reason: the nearest of -3, -1, 1, 3
        # is arithmetic, the sign is the first bit and "is it the big step" is the second.
        near = np.clip(np.round((v - 1.0) / 2.0) * 2.0 + 1.0, -3.0, 3.0)
        pair = np.empty(2 * len(near), dtype=np.uint8)
        pair[0::2] = (near < 0).astype(np.uint8)
        pair[1::2] = (np.abs(near) > 2).astype(np.uint8)
        steps.append(v)
        out.append(pair)
        t0 += count * sps
        done += count
        got += len(pair)
        if got > MAX_BITS:
            break
    resid = (float(np.mean(biases)) * SYM_RATE / (2 * np.pi)) if biases else 0.0
    bits = np.concatenate(out) if out else np.zeros(0, dtype=np.uint8)
    allsteps = np.concatenate(steps) if steps else np.zeros(0)
    return (bits, allsteps,
            {'offset_hz': off, 'residual_hz': resid, 'symbols': len(allsteps),
             'timing': float(best or 0.0)})


def quality(steps):
    """How far the phase steps sat from where they should be: 0 is perfect, and anything over about 0.3
    means the recording is too poor to read."""
    np = _np()
    if not len(steps):
        return 1.0
    near = np.array([min(IDEAL, key=lambda q: abs(q - v)) for v in steps])
    return float(np.sqrt(np.mean((near - np.asarray(steps)) ** 2)) / 2.0)


# ------------------------------------------------------------------------------- a recording to a bits file
OVERLAP_BITS = 240                 # how much of the previous chunk a new one is spliced onto
SPLICE_SEARCH = 4000               # how far into a new chunk to look for that overlap


def _splice(have, fresh, overlap=OVERLAP_BITS, search=SPLICE_SEARCH):
    """Join a chunk's bits onto what is already written, by finding the overlap rather than trusting it.

    Each chunk is demodulated on its own, so the matched filter clips symbols from both ends of it and the
    timing search can land a symbol either way. Butting the pieces together regardless leaves a gap at every
    join, the whole stream shifts, and a decoder has to re-synchronise again and again - the first version of
    this lost a third of the bits that way. So the tail already written is LOOKED FOR in the new chunk and
    only what follows it is appended; if it is not there, the chunk is appended whole and the join costs one
    burst, which a decoder's soft synchroniser is built to ride out.
    """
    np = _np()
    if not len(have) or not len(fresh):
        return fresh, False
    tail = np.asarray(have[-int(overlap):])
    top = np.asarray(fresh[:int(search) + len(tail)])
    if len(top) <= len(tail):
        return fresh, False
    best, at = -1, None
    for i in range(0, len(top) - len(tail), 2):          # even offsets: a symbol is two bits
        a = int(np.sum(top[i:i + len(tail)] == tail))
        if a > best:
            best, at = a, i
    if at is not None and best >= len(tail) - 2:         # allow a couple of wrong bits in the overlap
        return np.asarray(fresh[at + len(tail):]), True
    return fresh, False


def bits_in(path, out_path=None, max_secs=MAX_SECS, chunk=1 << 21, offset_hz=None):
    """Read a raw I/Q recording and write the bitstream a TETRA decoder takes: one byte per bit.

    Read in chunks so a three-minute recording at a megasample a second never sits in memory whole, with
    each chunk overlapping the last so the two can be spliced on their common bits (see _splice). The
    channel is found once, on the first chunk, and kept - a transmitter does not move mid-recording, and
    re-deciding per chunk would let a quiet stretch wander off onto noise.
    """
    import wave
    np = _np()
    if not os.path.isfile(str(path)):
        raise Refused('there is no such recording')
    with wave.open(str(path), 'rb') as w:
        if w.getnchannels() != 2 or w.getsampwidth() != 2:
            raise Refused('that is not a raw I/Q recording (it needs two channels of 16-bit samples)')
        rate = w.getframerate()
        total = w.getnframes()
        if rate < 2.5 * CHANNEL_HZ:
            raise Refused('%d samples a second is too slow for a 25 kHz channel' % rate)
        want = min(total, int(max_secs * rate))
        out = out_path or os.path.join(tempfile.mkdtemp(prefix='digi-tetra-'), 'rx.bits')
        wrote, off, qual, syms, resid, joins, gaps = 0, offset_hz, [], 0, [], 0, 0
        # the overlap in SAMPLES: a little more than the bits the splice needs, plus the symbols the
        # matched filter clips off each end of a chunk
        pad = int((OVERLAP_BITS / 2.0 + 40) * rate / SYM_RATE)
        with open(out, 'wb') as f:
            left = want
            carry = np.zeros(0, dtype=np.complex64)
            prev = np.zeros(0, dtype=np.uint8)
            while left > 0 or len(carry):
                take = min(int(chunk), left)
                raw = w.readframes(take) if take else b''
                left -= take
                a = np.frombuffer(raw, dtype='<i2').astype(np.float32) / 32768.0
                iq = np.concatenate([carry, (a[0::2] + 1j * a[1::2]).astype(np.complex64)])
                carry = iq[-pad:].copy() if (left > 0 and len(iq) > pad) else np.zeros(0, dtype=np.complex64)
                if len(iq) < pad:
                    break
                if off is None:
                    off = find_channel(iq, rate)
                bits, steps, info = demod(iq, rate, offset_hz=off)
                if not len(bits):
                    if not left:
                        break
                    continue
                fresh, joined = _splice(prev, bits)
                joins += 1 if joined else 0
                gaps += 0 if (joined or not len(prev)) else 1
                f.write(bytes(np.asarray(fresh).tolist()))
                wrote += len(fresh)
                prev = bits[-OVERLAP_BITS * 4:] if len(bits) > OVERLAP_BITS * 4 else bits
                syms += info['symbols']
                qual.append(quality(steps))
                resid.append(info['residual_hz'])
                if wrote > MAX_BITS or not left:
                    break
    return {'path': out, 'bits': wrote, 'symbols': syms, 'rate': rate, 'joins': joins, 'gaps': gaps,
            'secs': round(want / float(rate), 2), 'offset_hz': round(off or 0.0, 1),
            'residual_hz': round(float(sum(resid) / len(resid)) if resid else 0.0, 1),
            'quality': round(float(sum(qual) / len(qual)) if qual else 1.0, 4),
            'bursts': wrote // BURST_BITS}


# ------------------------------------------------------------------------------- what the decoder says
def have_decoder(path=DECODER):
    return os.path.exists(path) and os.access(path, os.X_OK)


RE_SLOT = re.compile(r'^(\S+)\s*:\s*TN/FN/MN\s*=\s*(\d+)/\s*(\d+)/\s*(\d+)(.*)$')


def frames_in(path, decoder=DECODER, timeout=300, limit=400):
    """Hand a bits file to the TETRA decoder and read back what it made of it.

    Only what the decoder prints is used, and only the network side of it: which logical channel, which
    timeslot, frame and multiframe, and whatever fields it names on the line. Speech is out of scope here
    by a decision that predates this module, so tetra-kit's recorder - the part that turns speech frames
    into audio - is not built and nothing here reassembles one.
    """
    if not have_decoder(decoder):
        raise Refused('the TETRA decoder is not on this kit')
    if not os.path.isfile(str(path)):
        raise Refused('that bits file is gone')
    try:
        r = subprocess.run([decoder, '-i', str(path)], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Refused('the TETRA decoder did not finish: %s' % str(exc)[:60])
    rows, chans = [], {}
    for line in (r.stdout or '').splitlines():
        m = RE_SLOT.match(line.strip())
        if not m:
            continue
        kind, tn, fn, mn, rest = m.group(1), int(m.group(2)), int(m.group(3)), int(m.group(4)), m.group(5)
        chans[kind] = chans.get(kind, 0) + 1
        if len(rows) < int(limit):
            rows.append({'channel': kind, 'tn': tn, 'fn': fn, 'mn': mn,
                         'detail': rest.strip()[:90]})
    return {'slots': sum(chans.values()), 'channels': chans, 'rows': rows,
            'synced': bool(chans), 'stderr': (r.stderr or '')[:200]}


def read_recording(path, out_dir=None, max_secs=MAX_SECS, offset_hz=None):
    """The whole job: a recording in, the channel found, the bits written, the decoder's verdict out."""
    d = out_dir or tempfile.mkdtemp(prefix='digi-tetra-')
    info = bits_in(path, out_path=os.path.join(d, 'rx.bits'), max_secs=max_secs, offset_hz=offset_hz)
    got = {'file': {'name': os.path.basename(str(path)), 'secs': info['secs'],
                    'sample_rate': info['rate']},
           'signal': {'offset_hz': info['offset_hz'], 'residual_hz': info['residual_hz'],
                      'quality': info['quality'], 'bits': info['bits'], 'bursts': info['bursts']},
           'decoder': None, 'rows': [], 'summary': ''}
    if have_decoder():
        try:
            dec = frames_in(info['path'])
            got['decoder'] = {'slots': dec['slots'], 'channels': dec['channels'], 'synced': dec['synced']}
            got['rows'] = dec['rows']
        except Refused as exc:
            got['decoder'] = {'err': str(exc)[:120]}
    got['summary'] = words(got)
    return got


def words(got):
    """One line for the screen, saying what was found and - when nothing was - what that means."""
    s = got['signal']
    head = ('%.1f s at %d samples a second; the channel %s, %d bits recovered (%d timeslots worth)'
            % (got['file']['secs'], got['file']['sample_rate'],
               ('found %+.1f kHz from the middle' % (s['offset_hz'] / 1000.0)) if s['offset_hz']
               else 'taken as centred',
               s['bits'], s['bursts']))
    if s['quality'] > 0.3:
        return head + '. The phase steps do not land where TETRA symbols land, so there is probably no ' \
                      'TETRA here - or it is too weak to read.'
    d = got.get('decoder') or {}
    if not d:
        return head + '. The TETRA decoder is not on this kit, so the bits were written but not interpreted.'
    if d.get('err'):
        return head + '. ' + d['err']
    if not d.get('synced'):
        return head + '. The decoder did not synchronise: the symbols are clean, so this is a signal of ' \
                      'some kind, but not a TETRA downlink.'
    chans = ', '.join('%s x%d' % (k, v) for k, v in sorted(d['channels'].items(), key=lambda kv: -kv[1]))
    return head + '. The decoder synchronised: %d timeslots (%s).' % (d['slots'], chans)
