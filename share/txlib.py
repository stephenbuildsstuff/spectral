# SPDX-License-Identifier: GPL-3.0-or-later
"""txlib: the radio-agnostic transmit path for Spectral - host-side I/Q synthesis fed to SoapySDR.

This is the TRANSMIT half of the sub-GHz work. It is the answer to "recompile the PortaPack transmit tools": the
PortaPack's apps cannot be retargeted (their baseband runs on the LPC43xx against that board's own hardware), but
their PROTOCOLS port fine when the waveform is synthesised here and handed to any SDR with a transmit channel.

Nothing in this module is specific to one radio. It builds complex samples and writes them to a SoapySDR stream, so
the same code drives a LimeSDR Micro, a HackRF, or anything else with TX - which is what stephenbuildsstuff asked for.

## The bridge from the receive half

`subghz.py` keeps each capture's rtl_433 **flex spec** (`m=OOK_PWM,s=320,l=960,r=964,g=0`) alongside its bits. That
pair is a complete description of the waveform, so this module can rebuild it. `bits_to_pulses` is the inverse of
rtl_433's slicer, and `pulses_to_bits` inverts it back again so the round trip can be tested without a radio.

The slicer conventions are taken from rtl_433's own source (`src/pulse_slicer.c`, `src/devices/flex.c`), not from
memory, because getting the polarity wrong would silently transmit inverted codes:
  - **OOK_PWM: a SHORT pulse is a 1, a LONG pulse is a 0.** ("'Short' 1 pulse" / "'Long' 0 pulse".)
  - **OOK_PPM: the pulses are fixed width and the GAP carries the bit - a SHORT gap is a 0, a LONG gap is a 1.**
  - **`invert` in a flex spec flips the SLICED BITS after the slicer runs**, not the pulse polarity. So a capture
    taken with `invert` reports already-flipped bits, and they must be flipped back before being re-modulated.

## How it is gated: ungated hand-use

stephenbuildsstuff's decision, matching job 334 for the Wi-Fi audit tools: there is **no signed-scope check here**. The operator
picks the target on the kit's own screen and presses the button. The authorization for a client engagement is
paperwork between stephenbuildsstuff and his client, not kit software.

What this module still enforces, because transmitting is destructive and irreversible:
  - **an ISM frequency allow-list** - see BANDS. This is a TYPO GUARD, not an authorization gate: it exists so a
    mistyped frequency cannot land in an aviation, marine or public-safety band. stephenbuildsstuff can widen it; it is here
    because the cost of the mistake is high and the cost of the check is nothing;
  - **a hard time cap** (HARD_MAX_SECS) on any one run, and a **bounded burst count** (MAX_REPEATS), so a send is
    always a handful of frames and never a continuous carrier;
  - **a low default power** (DEFAULT_GAIN_DB) that has to be raised deliberately;
  - **one transmission at a time**;
  - **every emission written to the on-kit audit log** - time, band, what was sent, repeats, duration - so an
    engagement report can cite exactly what left the antenna;
  - **a `Refused` exception on anything malformed**, raised before the radio is opened, so nothing half-formed ever
    reaches an antenna.

Not built here at all, and not a gate but a scope decision: jammers (operating one is illegal under FCC rules, which
is spectrum law and not something a client can consent to) and the apps that imitate public systems (GPS, ADS-B,
EPIRB, SAME, P25, VOR - they radiate into networks nobody at a venue owns). Those belong in a shielded enclosure or
nowhere.

## What is tested and what is not

The synthesis and every refusal are unit-tested. **The SoapySDR sink has never run against real hardware** - no
transmit-capable radio has been in this kit (the LimeSDR Micro has not shipped; there is no HackRF). This is the same
position `digi-listen.py` documents for its HackRF receive path: written, reviewed, not exercised.

The acceptance test when a TX radio arrives is a loopback: transmit a known capture, have rtl_433 decode it off the
air, and confirm the bits come back identical. Until that passes, treat the polarity conventions above as read from
source but unconfirmed in practice, and do not rely on this for an engagement finding.
"""
import json
import os
import re
import threading
import time

# ---------------------------------------------------------------------------
# the rails
# ---------------------------------------------------------------------------

# The ISM frequencies these tools are for. A typo guard, not an authorization gate (see the module docstring).
BANDS = (315.0, 390.0, 433.92, 868.3, 915.0)
BAND_SLACK_MHZ = 0.5              # how far off a band's centre a request may tune, so a real device can be matched
# The US amateur allocations, in MHz, listed individually rather than as broad ranges so that the bands this guard
# exists to protect are not swept in with them. Added 1 Dec 2026 at stephenbuildsstuff's request so the ham modes (APRS TX at
# 144.39, Morse, RTTY, SSTV) can run at all; he chose no callsign gate. 902-928 subsumes the 915 ISM centre.
# Two entries need care, and say so in their names because the screen shows the name:
#   * 219-220 MHz is an amateur allocation for point-to-point digital message forwarding only (47 CFR 97.303(l));
#     it is not refused here - which mode is sent is the operator's, like the licence - but it is labelled.
#   * 9 cm ends at 3450: amateur transmissions in 3450-3500 MHz had to stop by 14 April 2022, and 3300-3450
#     continues on a secondary basis. The LimeSDR Micro transmits in that range (3.3-3.8 GHz), so the table
#     must be right there. (It does not transmit at 2.4 GHz at all, whatever the 13 cm rows allow.)
HAM_BANDS = (
    (1.8, 2.0, '160 m'), (3.5, 4.0, '80 m'), (5.332, 5.405, '60 m'), (7.0, 7.3, '40 m'),
    (10.1, 10.15, '30 m'), (14.0, 14.35, '20 m'), (18.068, 18.168, '17 m'), (21.0, 21.45, '15 m'),
    (24.89, 24.99, '12 m'), (28.0, 29.7, '10 m'), (50.0, 54.0, '6 m'), (144.0, 148.0, '2 m'),
    (219.0, 220.0, '1.25 m (digital message forwarding only)'), (222.0, 225.0, '1.25 m'), (420.0, 450.0, '70 cm'),
    (902.0, 928.0, '33 cm'), (1240.0, 1300.0, '23 cm'), (2300.0, 2310.0, '13 cm'), (2390.0, 2450.0, '13 cm'),
    (3300.0, 3450.0, '9 cm'),
)
HARD_MAX_SECS = 30                # no single run transmits for longer than this
MAX_REPEATS = 20                  # a send is a bounded burst of frames, never a continuous carrier
DEFAULT_GAIN_DB = 0               # start at the bottom; raising it is a deliberate act
MAX_GAIN_DB = 40
DEFAULT_RATE = 1000000            # 1 MS/s: ample for pulse widths measured in hundreds of microseconds
MAX_SAMPLES = 60 * 10 ** 6        # a synthesis that would need more than this is refused rather than eating memory
# AND a guard in BYTES, because the sample count alone was not enough. Measured the hard way on 1 Dec 2026:
# an SSTV picture is a minute of transmission, which at the default megasample a second is 59 million complex
# samples - 472 MB before the modulation makes its working copies - and it slipped UNDER MAX_SAMPLES. The
# kernel killed the page server for running out of memory. A sample is 8 bytes as complex64, so this cap is
# what the kit can actually hold; the long modes are built at a lower rate now (see txmodes.FM_RATE) and this
# is the backstop that catches the next thing that forgets to.
MAX_BYTES = 256 * 10 ** 6
BYTES_PER_SAMPLE = 8


def check_size(n, what='that'):
    """How many samples a synthesis may be. Refused in whichever unit it broke, with the number in it."""
    n = int(n)
    if n <= 0:
        raise Refused('there is nothing to send')
    if n > MAX_SAMPLES:
        raise Refused('%s would need %d million samples; the limit is %d million. A long mode has to be '
                      'built at a lower sample rate.' % (what, n // 10 ** 6, MAX_SAMPLES // 10 ** 6))
    if n * BYTES_PER_SAMPLE > MAX_BYTES:
        raise Refused('%s would need %d MB of samples; this kit allows %d MB (it has 4 GB in all and the '
                      'page server has to live in it too). Build it at a lower sample rate.'
                      % (what, n * BYTES_PER_SAMPLE // 10 ** 6, MAX_BYTES // 10 ** 6))
    return n
AUDIT = os.environ.get('DIGI_TX_AUDIT') or os.path.expanduser('~/.local/state/digi-radio/tx-audit.log')
MODS = ('OOK_PWM', 'OOK_PPM')     # what this module can synthesise today

BITS_RE = re.compile(r'^[01]+$')


class Refused(Exception):
    """A request that will not be transmitted. Raised before any radio is opened, so nothing partial is emitted."""


def band_of(mhz):
    """The name of the band this frequency sits in, or None. ISM centres first, then the ham allocations."""
    for b in BANDS:
        if abs(mhz - b) <= BAND_SLACK_MHZ:
            return 'ISM %g MHz' % b
    for lo, hi, name in HAM_BANDS:
        if lo <= mhz <= hi:
            return 'amateur %s' % name
    return None


def check_band(mhz):
    """The requested frequency, or Refused. Returns the float so callers use the checked value.

    Allows the ISM centres and the US amateur allocations, and nothing else. The allocations are listed one by one
    rather than as a wide range precisely so that the frequencies this is here to protect stay refused: aviation
    (121.5), marine (156.8), public safety (155) and ADS-B (1090) fall in none of them, and a mistyped 43.392
    still does not become 433.92.

    On the amateur bands: transmitting on them requires a licence for the band used. That is the operator's
    responsibility, not something this function can establish - stephenbuildsstuff asked for them open, with no callsign gate
    (1 Dec 2026). Every emission is written to the audit log either way.
    """
    try:
        mhz = float(mhz)
    except (TypeError, ValueError):
        raise Refused('that is not a frequency')
    if band_of(mhz) is None:
        raise Refused('%.4f MHz is not a band this tool transmits on. It allows the ISM centres (%s) and the US '
                      'amateur allocations. This guard is here so a mistyped frequency cannot land in an '
                      'aviation, marine or public-safety band.'
                      % (mhz, ', '.join('%g' % b for b in BANDS)))
    return mhz


def check_edges(mhz, below_hz=0.0, above_hz=0.0, band_ok=None):
    """The centre AND the edges of what will be sent, or Refused. Returns the checked centre.

    check_band looks at the frequency the radio is tuned to. That is not all of the signal: a bench tone can be
    offset by up to half the sample rate, and a painted picture is hundreds of kHz wide, so either can leave a band
    whose centre is allowed. `below_hz` and `above_hz` are how far the signal reaches each side of the centre.
    An edge passes when it is in ANY allowed band (915 MHz sits in an ISM centre and in the 33 cm band at once).
    """
    gate = band_ok or check_band
    mhz = gate(mhz)
    for reach in (-abs(float(below_hz)), abs(float(above_hz))):
        if not reach:
            continue
        edge = mhz + reach / 1e6
        try:
            gate(edge)
        except Refused:
            raise Refused('%.4f MHz is allowed, but this signal would reach %.4f MHz, which is outside the band. '
                          'Tune further in from the edge, or make it narrower.' % (mhz, edge))
    return mhz


def check_secs(secs):
    try:
        secs = float(secs)
    except (TypeError, ValueError):
        raise Refused('that is not a length of time')
    if not secs > 0:                     # also catches NaN, which is neither above nor below zero
        raise Refused('a run needs a positive length')
    return min(HARD_MAX_SECS, secs)


def check_repeats(n):
    try:
        n = int(n)
    except (TypeError, ValueError):
        raise Refused('that is not a number of repeats')
    if n < 1:
        raise Refused('a send needs at least one frame')
    return min(MAX_REPEATS, n)


def check_gain(db):
    if db in (None, '', 'default'):
        return DEFAULT_GAIN_DB
    try:
        db = float(db)
    except (TypeError, ValueError):
        raise Refused('that is not a gain in dB')
    if not 0 <= db <= MAX_GAIN_DB:
        raise Refused('gain must be between 0 and %g dB' % MAX_GAIN_DB)
    return db


# ---------------------------------------------------------------------------
# bits <-> pulses (the inverse of rtl_433's slicer)
# ---------------------------------------------------------------------------

def flip_bits(bits):
    return ''.join('1' if c == '0' else '0' for c in bits)


def _widths(flex):
    """The short and long widths in microseconds, or Refused when the spec does not carry them."""
    s, l = flex.get('s'), flex.get('l')
    try:
        s, l = int(s), int(l)
    except (TypeError, ValueError):
        raise Refused('this capture has no short/long timing, so its waveform cannot be rebuilt')
    if not (0 < s < l):
        raise Refused('the capture\'s short/long timings make no sense (s=%r, l=%r)' % (s, l))
    return s, l


def bits_to_pulses(bits, flex):
    """[(pulse_us, gap_us), ...] for one frame.

    OOK_PWM - rtl_433 reads a SHORT pulse as 1 and a LONG pulse as 0. The gap is made the complement so the bit
    period stays constant, which is what real encoders do and what a receiver expects.
    OOK_PPM - the pulse is fixed width and the GAP carries the bit: SHORT gap 0, LONG gap 1.
    """
    bits = str(bits or '')
    if not BITS_RE.match(bits):
        raise Refused('a frame must be a string of 0s and 1s')
    mod = str(flex.get('m') or '').upper()
    if mod not in MODS:
        raise Refused('%s is not a modulation this kit can synthesise yet (it can do %s)'
                      % (mod or 'an unnamed modulation', ' and '.join(MODS)))
    if flex.get('invert'):
        bits = flip_bits(bits)          # the capture reported post-inversion bits; undo it before re-modulating
    s, l = _widths(flex)
    out = []
    for b in bits:
        if mod == 'OOK_PWM':
            out.append((s, l) if b == '1' else (l, s))
        else:                            # OOK_PPM
            out.append((s, s if b == '0' else l))
    return out


def pulses_to_bits(pulses, flex):
    """The inverse, by rtl_433's own rule, so a round trip can be checked without a radio.

    Note this tests this module against itself: it confirms the timing maths and the polarity as read from
    rtl_433's source, NOT rtl_433's actual behaviour. Only an over-the-air loopback does that.
    """
    mod = str(flex.get('m') or '').upper()
    if mod not in MODS:
        raise Refused('%s is not a modulation this kit can synthesise yet' % (mod or 'an unnamed modulation'))
    s, l = _widths(flex)
    mid = (s + l) / 2.0
    bits = ''
    for pulse, gap in pulses:
        if mod == 'OOK_PWM':
            bits += '1' if pulse < mid else '0'       # short pulse = 1, long pulse = 0
        else:
            bits += '0' if gap < mid else '1'         # short gap = 0, long gap = 1
    if flex.get('invert'):
        bits = flip_bits(bits)
    return bits


def frame_us(pulses, flex):
    """How long one frame takes, including the gap that separates it from the next.

    The gap matters more than it looks. rtl_433 ends a message on a gap that EXCEEDS reset_limit (`r`), so a gap of
    exactly `r` would run two frames together into one row. When the spec names a gap (`g`) that is used; otherwise
    the gap is the larger of `r` plus one short width and 31 short widths - the second being the sync gap the common
    OOK encoders actually send (EV1527 and friends idle for about 31 clocks between frames), so the waveform both
    satisfies the slicer and looks like a real remote.
    """
    body = sum(p + g for p, g in pulses)
    return body + term_pulse_us(flex) + inter_frame_us(flex)


def term_pulse_us(flex):
    """OOK_PPM carries each bit in the GAP after a fixed-width pulse, so the last bit's gap needs a pulse after it
    to end it - otherwise it runs into the inter-frame gap and rtl_433 loses the final bit. Confirmed on the kit:
    without this, a 24-bit PPM frame came back as 23 bits. Real PPM encoders send the same terminating pulse.
    PWM needs none: there each bit's own pulse width carries the data."""
    if str(flex.get('m') or '').upper() != 'OOK_PPM':
        return 0
    s, _ = _widths(flex)
    return s


def measured_frame_gap(flex):
    """The gap between frames that a CAPTURE's own spec carries, in microseconds - or None when it carries none.

    rtl_433's analyser describes what it heard with two gap figures, and they are easy to read the wrong way
    round. This module did until 3 December 2026. `g` is the longest gap INSIDE a frame, put one microsecond
    past the long data gap (s=300, l=900 gives g=901). `r` is one past the longest gap it saw at all - and
    with a remote held down, that is the gap BETWEEN frames. inter_frame_us() used to take any named `g` as
    the gap between frames, so a replayed gap-coded capture came out with its frames 901 us apart: run
    together. rtl_433 said so plainly once it was asked with a capture shaped like a real one - three 24-bit
    frames read back as a single 72-bit row - and no receiver would have taken it. The earlier tests all used
    specs written by hand, with g=0, and never met this.

    A `g` that is no longer than a data gap cannot be a gap between frames. When the spec has one, and an `r`
    beyond it, the gap between frames is the one that was measured: r - 1.
    """
    try:
        _, l = _widths(flex)
        g, r = int(flex.get('g') or 0), int(flex.get('r') or 0)
    except (Refused, TypeError, ValueError):
        return None
    if 0 < g <= l + max(2, l // 10) and r > g:
        return r - 1
    return None


def inter_frame_us(flex):
    m = measured_frame_gap(flex)
    if m is not None:
        return m                             # a capture's own: the frame goes back out spaced as it was heard
    s, l = _widths(flex)
    g = flex.get('g')
    try:
        g = int(g)
    except (TypeError, ValueError):
        g = 0
    if g > l + max(2, l // 10):
        return g                             # a gap WRITTEN into a spec (ours: a named remote, KeeLoq's guard)
    try:
        r = int(flex.get('r') or 0)
    except (TypeError, ValueError):
        r = 0
    return max(r + s, 31 * s)


# ---------------------------------------------------------------------------
# synthesis (numpy, imported lazily so this module loads on a kit without it)
# ---------------------------------------------------------------------------

def _np():
    try:
        import numpy
    except ImportError:
        raise Refused('numpy is not installed on this kit, so a waveform cannot be built')
    return numpy


def plan(bits, flex, repeats=1, rate=DEFAULT_RATE):
    """What a send would be, without building or transmitting it. Safe to call for a preview."""
    pulses = bits_to_pulses(bits, flex)
    repeats = check_repeats(repeats)
    one = frame_us(pulses, flex)
    total_us = one * repeats
    n = int(round(total_us * 1e-6 * rate))
    check_size(n, 'that burst')
    return {'bits': len(bits), 'modulation': str(flex.get('m') or '').upper(), 'pulses': len(pulses),
            'repeats': repeats, 'frame_us': one, 'total_us': total_us, 'secs': total_us / 1e6,
            'samples': n, 'rate': rate}


def ook_iq(pulses, flex, repeats=1, rate=DEFAULT_RATE, amp=0.9):
    """One or more frames of on-off keying as complex samples. The carrier is the radio's own centre frequency, so
    'on' is a constant and 'off' is zero - no mixing is needed here."""
    np = _np()
    repeats = check_repeats(repeats)
    tail_us = inter_frame_us(flex)
    term_us = term_pulse_us(flex)
    per = []
    for p, g in pulses:
        per.append((1, p))
        per.append((0, g))
    if term_us > 0:
        per.append((1, term_us))      # ends the last bit's gap (PPM); see term_pulse_us
    if tail_us > 0:
        per.append((0, tail_us))
    total = int(round(sum(us for _, us in per) * repeats * 1e-6 * rate))
    check_size(total, 'that burst')
    out = np.zeros(total, dtype=np.complex64)
    i = 0
    for _ in range(repeats):
        for level, us in per:
            n = int(round(us * 1e-6 * rate))
            if n <= 0:
                continue
            if i + n > total:
                n = total - i
            if level:
                out[i:i + n] = np.complex64(amp)
            i += n
    return out


def tone_iq(offset_hz=0.0, secs=1.0, rate=DEFAULT_RATE, amp=0.5):
    """The bench signal generator: a steady carrier, optionally offset from the radio's centre. For feeding a
    receiver under test through a dummy load or a shielded enclosure."""
    np = _np()
    secs = check_secs(secs)
    n = int(round(secs * rate))
    check_size(n, 'that tone')
    t = np.arange(n, dtype=np.float32) / float(rate)
    return (amp * np.exp(2j * np.pi * float(offset_hz) * t)).astype(np.complex64)


# ---------------------------------------------------------------------------
# the rest of the modulations
# ---------------------------------------------------------------------------
#
# OOK above covers the sub-GHz remote family. These cover what the PortaPack's other transmit apps need:
#   FSK          TPMS TX, MDC-1200 TX, RTTY TX, SubGhz Chat
#   AFSK (Bell)  APRS TX, KISS TNC - audio tones, then FM
#   CW           Morse TX
#   FM audio     Soundboard, Microphone, SSTV
#   raw I/Q      Replay, Remote, Spectrum Painter
#
# Everything here builds a baseband array around 0 Hz; the radio's own centre frequency is the carrier, and
# `send()` applies the rails before anything reaches an antenna.

MORSE = {
    'A': '.-', 'B': '-...', 'C': '-.-.', 'D': '-..', 'E': '.', 'F': '..-.', 'G': '--.', 'H': '....',
    'I': '..', 'J': '.---', 'K': '-.-', 'L': '.-..', 'M': '--', 'N': '-.', 'O': '---', 'P': '.--.',
    'Q': '--.-', 'R': '.-.', 'S': '...', 'T': '-', 'U': '..-', 'V': '...-', 'W': '.--', 'X': '-..-',
    'Y': '-.--', 'Z': '--..', '0': '-----', '1': '.----', '2': '..---', '3': '...--', '4': '....-',
    '5': '.....', '6': '-....', '7': '--...', '8': '---..', '9': '----.', '.': '.-.-.-', ',': '--..--',
    '?': '..--..', "'": '.----.', '/': '-..-.', '(': '-.--.', ')': '-.--.-', ':': '---...', '=': '-...-',
    '+': '.-.-.', '-': '-....-', '"': '.-..-.', '@': '.--.-.',
}


def morse_keying(text, wpm=15):
    """[(on, seconds), ...] for `text`, by the PARIS standard: a dot is 1.2/wpm seconds, a dash is three dots,
    the gap inside a character is one dot, between characters three, between words seven."""
    try:
        wpm = float(wpm)
    except (TypeError, ValueError):
        raise Refused('that is not a speed in words per minute')
    if not 1 <= wpm <= 100:
        raise Refused('Morse speed must be between 1 and 100 wpm')
    dot = 1.2 / wpm
    out, words = [], [w for w in str(text or '').upper().split(' ') if w]
    if not words:
        raise Refused('there is nothing to send')
    for wi, word in enumerate(words):
        chars = [c for c in word if c in MORSE]
        if not chars:
            continue
        for ci, ch in enumerate(chars):
            for si, sym in enumerate(MORSE[ch]):
                out.append((1, dot * (3 if sym == '-' else 1)))
                if si < len(MORSE[ch]) - 1:
                    out.append((0, dot))
            if ci < len(chars) - 1:
                out.append((0, dot * 3))
        if wi < len(words) - 1:
            out.append((0, dot * 7))
    if not out:
        raise Refused('none of that text can be sent in Morse')
    return out


def keying_iq(keying, rate=DEFAULT_RATE, amp=0.9, tone_hz=0.0):
    """On/off keyed samples from [(on, seconds), ...]. tone_hz offsets the carrier from the radio's centre."""
    np = _np()
    total = int(round(sum(s for _, s in keying) * rate))
    check_size(total, 'that')
    if total <= 0:
        raise Refused('there is nothing to send')
    out = np.zeros(total, dtype=np.complex64)
    i = 0
    for on, secs in keying:
        n = int(round(secs * rate))
        if n <= 0:
            continue
        n = min(n, total - i)
        if on and n > 0:
            if tone_hz:
                t = (np.arange(i, i + n, dtype=np.float64)) / float(rate)
                out[i:i + n] = (amp * np.exp(2j * np.pi * float(tone_hz) * t)).astype(np.complex64)
            else:
                out[i:i + n] = np.complex64(amp)
        i += n
        if i >= total:
            break
    return out


def cw_iq(text, wpm=15, rate=DEFAULT_RATE, amp=0.9, tone_hz=0.0):
    """Morse TX: `text` keyed at `wpm`."""
    return keying_iq(morse_keying(text, wpm), rate=rate, amp=amp, tone_hz=tone_hz)


def fsk_iq(bits, baud, dev_hz, rate=DEFAULT_RATE, amp=0.9):
    """Two-level FSK: a 1 goes +dev above the centre, a 0 goes -dev below, one symbol per bit.

    The phase is integrated rather than restarted each symbol, so the output is phase-continuous - which is what
    a real FSK transmitter does and what a receiver's discriminator expects.
    """
    np = _np()
    bits = str(bits or '')
    if not BITS_RE.match(bits):
        raise Refused('a frame must be a string of 0s and 1s')
    try:
        baud, dev_hz = float(baud), float(dev_hz)
    except (TypeError, ValueError):
        raise Refused('baud and deviation must be numbers')
    if baud <= 0 or dev_hz <= 0:
        raise Refused('baud and deviation must be positive')
    if dev_hz * 2 > rate / 2.0:
        raise Refused('a deviation of %g Hz does not fit in a %g Hz window' % (dev_hz, rate))
    spb = int(round(rate / baud))
    if spb < 4:
        # Four samples a symbol is already marginal; below that the symbol edges land between samples and the
        # timing a receiver measures stops matching what was asked for. A test caught 2 slipping through.
        raise Refused('%g baud is too fast for a %g Hz sample rate (only %d samples a symbol)'
                      % (baud, rate, spb))
    total = spb * len(bits)
    check_size(total, 'that')
    freq = np.repeat(np.array([dev_hz if b == '1' else -dev_hz for b in bits], dtype=np.float64), spb)
    phase = np.cumsum(2 * np.pi * freq / float(rate))
    return (amp * np.exp(1j * phase)).astype(np.complex64)


def afsk_audio(bits, baud=1200.0, mark=1200.0, space=2200.0, rate=48000):
    """Bell 202 audio for APRS and KISS TNC: a 1 is the mark tone, a 0 the space tone, phase-continuous.

    This is AUDIO, not RF. Feed it to fm_iq() - that is how a real packet station works, and why APRS TX needs
    both stages.
    """
    np = _np()
    bits = str(bits or '')
    if not BITS_RE.match(bits):
        raise Refused('a frame must be a string of 0s and 1s')
    spb = int(round(rate / float(baud)))
    if spb < 2:
        raise Refused('%g baud is too fast for a %g Hz audio rate' % (baud, rate))
    f = np.repeat(np.array([mark if b == '1' else space for b in bits], dtype=np.float64), spb)
    phase = np.cumsum(2 * np.pi * f / float(rate))
    return np.sin(phase).astype(np.float32)


def fm_iq(audio, audio_rate, rate=DEFAULT_RATE, dev_hz=2500.0, amp=0.9):
    """FM-modulate an audio array up to the radio's sample rate. Soundboard, Microphone, SSTV and APRS all end
    here. dev_hz is the peak deviation - 2.5 kHz is narrow FM, 75 kHz is broadcast."""
    np = _np()
    a = np.asarray(audio, dtype=np.float64)
    if a.size == 0:
        raise Refused('there is no audio to send')
    peak = float(np.max(np.abs(a)))
    if peak > 0:
        a = a / peak                                   # normalise, so dev_hz really is the peak deviation
    n = int(round(a.size * float(rate) / float(audio_rate)))
    check_size(n, 'that')
    if n <= 0:
        raise Refused('there is no audio to send')
    idx = np.linspace(0, a.size - 1, n)
    up = np.interp(idx, np.arange(a.size), a)          # resample to the radio's rate
    phase = np.cumsum(2 * np.pi * float(dev_hz) * up / float(rate))
    return (amp * np.exp(1j * phase)).astype(np.complex64)


def iq_from_wav(path, max_secs=None):
    """Load a recorded I/Q WAV as complex samples, for Replay and Remote.

    The Rec tab writes SDR++'s format: 16-bit stereo, I in the left channel and Q in the right, named with the
    centre frequency. Returns (samples, rate).
    """
    np = _np()
    import wave
    try:
        w = wave.open(str(path), 'rb')
    except Exception as exc:
        raise Refused('that recording could not be opened: %s' % str(exc)[:60])
    with w:
        ch, width, rate, frames = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        if ch != 2:
            raise Refused('an I/Q recording has two channels (I and Q); this one has %d' % ch)
        if width != 2:
            raise Refused('this tool reads 16-bit I/Q recordings; this one is %d-bit' % (width * 8))
        want = frames if max_secs is None else min(frames, int(float(max_secs) * rate))
        check_size(want, 'that recording')
        raw = w.readframes(want)
    a = np.frombuffer(raw, dtype='<i2').astype(np.float32) / 32768.0
    return (a[0::2] + 1j * a[1::2]).astype(np.complex64), rate


# ---------------------------------------------------------------------------
# the radio
# ---------------------------------------------------------------------------

_busy = [False]          # one transmission at a time (read it freely; take it with claim(), give it back with release())
_claim = threading.Lock()


def claim():
    """Take the transmitter, or say it is taken. Testing the flag and setting it are one step here: a burst and a
    key press arriving together cannot both pass."""
    with _claim:
        if _busy[0]:
            return False
        _busy[0] = True
        return True


def release():
    _busy[0] = False


_stop = [False]          # asked to end now (stop())
_seen = [[]]             # what tx_devices() last found: reused while a transmission is going on


def tx_devices():
    """Every SoapySDR device with a transmit channel. [] when SoapySDR is missing or no such radio is plugged in,
    which is the normal state of this kit today.

    Finding out means OPENING each radio, and the screen asks about once a second - so while a transmission is
    going on this answers from what it found last, rather than opening the radio that is busy sending."""
    if _busy[0]:
        return list(_seen[0])
    try:
        import SoapySDR
    except ImportError:
        return []
    try:
        found = SoapySDR.Device.enumerate()
    except Exception:
        return []
    out = []
    for kw in found:
        d = dict(kw)
        try:
            dev = SoapySDR.Device(kw)
            n = dev.getNumChannels(SoapySDR.SOAPY_SDR_TX)
        except Exception:
            continue
        if n and int(n) > 0:
            out.append({'driver': d.get('driver', ''), 'label': d.get('label', d.get('driver', 'radio')),
                        'channels': int(n), 'args': d})
    _seen[0] = list(out)
    return out


_seen_at = [0.0]


def tx_devices_cached(ttl=10.0):
    """tx_devices() for the screen: the answer from the last `ttl` seconds. Finding out opens every radio, and the
    page asks about once a second on every screen; a transmit radio does not come and go that fast. send() and the
    HAM key still ask tx_devices() itself, so what is about to transmit is never decided from an old answer."""
    if _busy[0] or time.time() - _seen_at[0] < ttl:
        return list(_seen[0])
    out = tx_devices()
    _seen_at[0] = time.time()
    return out


def log(kind, mhz=None, detail='', secs=None, repeats=None, path=None):
    """One line per emission, so an engagement report can say exactly what left the antenna."""
    p = path or AUDIT
    rec = {'t': time.time(), 'kind': kind, 'mhz': mhz, 'detail': str(detail)[:200],
           'secs': round(secs, 3) if secs is not None else None, 'repeats': repeats}
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'a') as fh:
            fh.write(json.dumps(rec, sort_keys=True) + '\n')
        log_ok[0] = True
    except OSError:
        log_ok[0] = False                # not a refusal (the operator still decides); send() passes it on
    return rec


log_ok = [True]          # whether the last audit line reached the file
TAIL_BYTES = 65536       # the screen shows the last few lines once a second: read the end, not the whole file


def audit_tail(n=20, path=None):
    p = path or AUDIT
    try:
        with open(p, 'rb') as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(0, size - TAIL_BYTES))
            chunk = fh.read().decode('utf-8', 'replace')
        lines = chunk.splitlines()
        if size > TAIL_BYTES:
            lines = lines[1:]            # the first line of the chunk may be cut in half
        lines = lines[-max(1, int(n)):]
    except OSError:
        return []
    out = []
    for ln in lines:
        try:
            j = json.loads(ln)
        except ValueError:
            continue
        if isinstance(j, dict):
            out.append(j)
    return out




def stop():
    """End the transmission in progress at its next block of samples (a sixth of a second at most).

    Returns whether there was one to end. What had already been sent is logged as what it was, marked stopped.
    """
    _stop[0] = True
    return _busy[0]


def send(samples, mhz, rate=DEFAULT_RATE, gain=None, kind='send', detail='', repeats=None, dry_run=False,
         band_ok=None):
    """Put built samples on the air. Every rail is checked BEFORE the radio is opened.

    `dry_run=True` validates and logs the intent without transmitting, which is how the tests and the page's
    preview exercise this path - there is no transmit-capable radio in this kit yet.

    `band_ok` is the frequency gate: the default (None) is `check_band`, the ISM centres and the amateur
    allocations. A caller that transmits in a band of its own passes its own checker - RDS passes the FM-broadcast
    check so the FM band opens for RDS alone, not for the generic tone/OOK paths (stephenbuildsstuff's choice, 3 Dec 2026).
    """
    mhz = (band_ok or check_band)(mhz)
    gain = check_gain(gain)
    secs = len(samples) / float(rate) if rate else 0.0
    if secs > HARD_MAX_SECS:
        raise Refused('that would transmit for %.1f s; the limit for one run is %g s' % (secs, HARD_MAX_SECS))
    devs = tx_devices()
    if dry_run:
        log(kind + ':dry-run', mhz, detail, secs, repeats)
        return {'sent': False, 'dry_run': True, 'mhz': mhz, 'secs': secs, 'gain': gain,
                'radios': [d['label'] for d in devs]}
    if not devs:
        raise Refused('no radio with a transmit channel is on this kit. The LimeSDR Micro has not arrived and '
                      'there is no HackRF here, so nothing can be transmitted yet.')
    if not claim():
        raise Refused('a transmission is already running')
    _stop[0], stopped, i = False, False, 0
    try:
        import SoapySDR
        dev = SoapySDR.Device(devs[0]['args'])
        dev.setSampleRate(SoapySDR.SOAPY_SDR_TX, 0, float(rate))
        dev.setFrequency(SoapySDR.SOAPY_SDR_TX, 0, float(mhz) * 1e6)
        dev.setGain(SoapySDR.SOAPY_SDR_TX, 0, float(gain))
        st = dev.setupStream(SoapySDR.SOAPY_SDR_TX, SoapySDR.SOAPY_SDR_CF32, [0])
        dev.activateStream(st)
        try:
            chunk = 16384
            while i < len(samples):
                if _stop[0]:                 # stop(): end here, with the stream closed properly below
                    stopped = True
                    break
                part = samples[i:i + chunk]
                r = dev.writeStream(st, [part], len(part), timeoutUs=int(2e6))
                got = getattr(r, 'ret', r)
                if not isinstance(got, int) or got <= 0:
                    raise Refused('the radio stopped accepting samples part way through')
                i += got
        finally:
            dev.deactivateStream(st)
            dev.closeStream(st)
    finally:
        release()
        if i:                                # whatever did go out is written down, however the run ended
            log(kind + (':stopped' if stopped else '' if i >= len(samples) else ':cut-short'), mhz, detail,
                i / float(rate), repeats)
    return {'sent': True, 'dry_run': False, 'stopped': stopped, 'mhz': mhz, 'secs': i / float(rate), 'gain': gain,
            'radio': devs[0]['label'], 'logged': log_ok[0]}


def replay_capture(cap, mhz=None, repeats=3, rate=DEFAULT_RATE, gain=None, dry_run=False):
    """Rebuild a capture saved by subghz.py and put it back on the air.

    This only makes sense for a FIXED code - a rolling one will not be accepted by its receiver, and the capture
    itself says which it is. Refused outright when the capture is known to be rolling, so a pointless emission is
    not made by accident.
    """
    if not isinstance(cap, dict):
        raise Refused('that is not a capture')
    verdict = cap.get('proved') or cap.get('repeats')
    if verdict == 'rolling':
        raise Refused('this capture is a rolling code, so replaying it would do nothing: its receiver has already '
                      'moved past this code. Nothing was transmitted.')
    rows = cap.get('rows') or []
    bits = (max(rows, key=lambda r: r.get('bits') or 0).get('binary') if rows else '') or ''
    if not bits:
        raise Refused('this capture has no sliced bits, so its waveform cannot be rebuilt')
    flex = cap.get('flex')
    if not isinstance(flex, dict) or not flex:
        import subghz
        flex = subghz.parse_flex(cap.get('flex_spec') or '')
    pulses = bits_to_pulses(bits, flex)
    repeats = check_repeats(repeats)
    samples = ook_iq(pulses, flex, repeats=repeats, rate=rate)
    detail = '%d bits %s %s' % (len(bits), str(flex.get('m') or ''), cap.get('code_hex') or '')
    return send(samples, mhz if mhz is not None else cap.get('mhz'), rate=rate, gain=gain,
                kind='replay', detail=detail, repeats=repeats, dry_run=dry_run)
