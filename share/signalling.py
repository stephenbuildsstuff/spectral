# SPDX-License-Identifier: GPL-3.0-or-later
"""signalling: calling ONE unit or ONE pager - selective-call tone sequences, DTMF, and POCSAG.

WHAT THIS IS FOR. Two jobs that look different and are the same shape. A venue's two-way radios signal each
other with a short tone sequence that names a unit (selective call, and the same sequences carry an emergency
or an all-call). A venue's coaster pagers are POCSAG: an address, a function, and sometimes text. Both are
"say something to one device, by number", and both are PUBLISHED standards, which is what makes them
buildable here at all.

THE PAGER RULE, and the two times it moved. Our own rule barred all pager traffic - POCSAG, FLEX and 2-Tone,
receive and transmit - from the day the tools were scoped. stephenbuildsstuff has lifted it twice, and the two lifts are
not the same shape, so both are written out here:

  1. **1 Dec 2026, POCSAG for COASTER PAGERS, receive AND transmit.** So a venue's own buzzer system can be
     proved to work and a dead transmitter found. POCSAG here is addressed, short, and aimed at the equipment
     in front of you; it is not a tool for sending anything to anybody's pager.
  2. **1 Dec 2026, FLEX and 2-Tone, RECEIVE only**, as part of making this kit a complete replacement for the
     PortaPack for security research. Transmit on both stays barred and that is not in question: 2-Tone
     transmit could dispatch a fire department.

WHAT stephenbuildsstuff WAS TOLD BEFORE THE SECOND LIFT, because he decided it twice and the second time on better
information. The first advice given was that 2-Tone was the risky one for carrying patient information and
FLEX the defensible one. That was BACKWARDS, and saying so is the point of this paragraph:

  * **2-Tone is tone-only.** What a decoder yields is a pair of tones - an address, nothing more. The voice
     announcement that follows is plain FM that any scanner already hears and that no decoder produces. US
     law treats tone-only paging as outside the definition of a protected electronic communication.
  * **FLEX carries alphanumeric message TEXT**, and there is no tone-only carve-out for content. A FLEX
     decoder puts dispatch details, names and addresses on the screen.

Told that, stephenbuildsstuff chose both anyway, knowing FLEX decodes message content. That is his call on his own kit for
passive receive, and it is recorded here rather than left implicit. Nothing about it is legal advice.

ALSO RECEIVE ONLY, and new with the second lift: **EAS**, the SAME alert headers off NOAA weather radio.
Those are a public broadcast meant for everyone, so reading them was never the question. SAME *transmit*
stays on the not-built list and always will - it imitates the Emergency Alert System.

HOW EVERY PIECE IS CHECKED - and this is the whole reason the list below is the length it is. multimon-ng is
a decoder for all of these, written by somebody else, and it reads from a file. So each standard is built
here, handed to multimon-ng, and has to come back as the digits or the message we asked for. Seven selcall
families do; one does not, and so it is not here:

  * SHIPPED, read back exactly: ZVEI1, ZVEI2, ZVEI3, DZVEI, CCIR, EEA, EIA, and DTMF.
  * NOT SHIPPED: PZVEI. The reference's table for it has no 0 and no repeat tone, so our encoder could build a
    sequence that nothing can read back - which is precisely the case the rule in brands.py exists to refuse.

The tone tables were not taken on trust either. Four of them (ZVEI1, DZVEI, EEA, EIA) matched the published
figures first time. Three did not: the letters A-F sit on different tones than the first source said. Rather
than pick a source and hope, each family's sixteen tones were sent ONE AT A TIME and the decoder asked what it
calls each one, which is how the tables here were settled (ZVEI3's digits turned out to be ZVEI1's, and
CCIR's A, C and F are permuted against the first table tried). The test sends all sixteen of every family and
requires them back in order, so a wrong tone cannot survive a build.

TWO-TONE IS OURS, AND IT CLAIMS NOTHING IT CANNOT MEASURE. multimon-ng has no two-tone decoder, so that half
is written here: it finds stretches of steady single tone, measures each one's frequency by interpolating the
spectral peak (0.03 % on a synthesised pair, and it still reads one at 12 dB), and reports the two tones and
how long each lasted. It does NOT map them to a pager, because which pair belongs to which pager is set by
that system's own programming - the same stance mdc.py takes with its op and arg bytes, and for the same
reason: there is no table here that was not measured.

MDC-1200 IS NOW IN mdc.py, and this paragraph used to say it could not ship. The reason it gave was that
Motorola publishes no frame specification and nothing on this kit decodes it, so there was nothing to check
an encoder against. The second half of that was wrong about the build box: a reference implementation exists
there, and on 1 December 2026 stephenbuildsstuff's standing rule became "reverse engineer anything" with no published
spec. So the format was measured off that implementation used strictly as a black box - its encoder as a
signal source, its decoder as an oracle, its algorithm source deliberately unread - and our frames now come
out bit for bit identical to its encoder's while its decoder reads ours back. See mdc.py, which gives the
whole account. What the seven families above still do better is that they are PUBLISHED: a selective call
can be checked by anyone against a standard, and an MDC frame can only be checked against another
implementation.

ONE BAND FINDING, for stephenbuildsstuff rather than for the code. Low-cost coaster systems sit on 433.92 MHz, which is in
the transmit guard already. The Long Range Systems-style venue pagers in the United States sit around
467.75-467.9375 MHz, which is Part 90 land-mobile - NOT an ISM centre, and not in the guard. Adding it would
be a licensing decision, not a code change, so it has not been added: a 467 MHz system can be RECEIVED here
(receive has no band guard) but not transmitted to.

NOTHING HERE TRANSMITS. It builds samples for txlib, which applies the band guard, the 30 s cap, the burst
limit and the audit log - and which has no transmit-capable radio to use until the LimeSDR Micro is fitted.
"""
import os
import re
import subprocess
import tempfile

MULTIMON = os.environ.get('DIGI_MULTIMON', 'multimon-ng')
AUDIO_RATE = 22050                 # what multimon-ng reads as raw signed 16-bit
LEAD_SECS = 0.08                   # quiet before and after, so a decoder has an edge to find
MAX_DIGITS = 20
MAX_TEXT = 80

# ---------------------------------------------------------------------------------------------------------
# selective call: the tone sequences that name one radio
# ---------------------------------------------------------------------------------------------------------
# Each family is {symbol: Hz}, a tone length in milliseconds, and the symbol that stands for "the same digit
# again" (a repeated digit is never sent as the same tone twice - a decoder could not tell one long tone from
# two). Every table here was read back symbol for symbol from multimon-ng; see the module docstring.
SELCALL = {
    'ZVEI1': {'ms': 70.0, 'repeat': 'E', 'tones': {
        '0': 2400, '1': 1060, '2': 1160, '3': 1270, '4': 1400, '5': 1530, '6': 1670, '7': 1830, '8': 2000,
        '9': 2200, 'A': 2800, 'B': 810, 'C': 970, 'D': 885, 'E': 2600, 'F': 680}},
    'ZVEI2': {'ms': 70.0, 'repeat': 'E', 'tones': {
        '0': 2400, '1': 1060, '2': 1160, '3': 1270, '4': 1400, '5': 1530, '6': 1670, '7': 1830, '8': 2000,
        '9': 2200, 'A': 885, 'B': 825, 'C': 740, 'D': 680, 'E': 970, 'F': 2600}},
    'ZVEI3': {'ms': 70.0, 'repeat': 'E', 'tones': {
        '0': 2400, '1': 1060, '2': 1160, '3': 1270, '4': 1400, '5': 1530, '6': 1670, '7': 1830, '8': 2000,
        '9': 2200, 'A': 885, 'B': 810, 'C': 2800, 'D': 680, 'E': 970, 'F': 2600}},
    'DZVEI': {'ms': 70.0, 'repeat': 'E', 'tones': {
        '0': 2200, '1': 970, '2': 1060, '3': 1160, '4': 1270, '5': 1400, '6': 1530, '7': 1670, '8': 1830,
        '9': 2000, 'A': 825, 'B': 740, 'C': 2600, 'D': 885, 'E': 2400, 'F': 680}},
    'CCIR': {'ms': 100.0, 'repeat': 'E', 'tones': {
        '0': 1981, '1': 1124, '2': 1197, '3': 1275, '4': 1358, '5': 1446, '6': 1540, '7': 1640, '8': 1747,
        '9': 1860, 'A': 2400, 'B': 930, 'C': 2247, 'D': 991, 'E': 2110, 'F': 1055}},
    'EEA': {'ms': 40.0, 'repeat': 'E', 'tones': {
        '0': 1981, '1': 1124, '2': 1197, '3': 1275, '4': 1358, '5': 1446, '6': 1540, '7': 1640, '8': 1747,
        '9': 1860, 'A': 1055, 'B': 930, 'C': 2400, 'D': 991, 'E': 2110, 'F': 2247}},
    'EIA': {'ms': 33.0, 'repeat': 'E', 'tones': {
        '0': 600, '1': 741, '2': 882, '3': 1023, '4': 1164, '5': 1305, '6': 1446, '7': 1587, '8': 1728,
        '9': 1869, 'A': 2151, 'B': 2433, 'C': 2010, 'D': 2292, 'E': 459, 'F': 1091}},
}
NOT_SHIPPED = {'PZVEI': 'the reference decoder\'s table for it has no 0 and no repeat tone, so a sequence '
                        'built here could not be read back - and an unverifiable frame does not ship'}

# DTMF, the published pair-per-key table. Used for selective call on a lot of commercial radio too.
DTMF_ROWS = (697, 770, 852, 941)
DTMF_COLS = (1209, 1336, 1477, 1633)
DTMF_KEYS = {'1': (0, 0), '2': (0, 1), '3': (0, 2), 'A': (0, 3),
             '4': (1, 0), '5': (1, 1), '6': (1, 2), 'B': (1, 3),
             '7': (2, 0), '8': (2, 1), '9': (2, 2), 'C': (2, 3),
             '*': (3, 0), '0': (3, 1), '#': (3, 2), 'D': (3, 3)}
DTMF_MS = 120.0
DTMF_GAP_MS = 60.0

# ---------------------------------------------------------------------------------------------------------
# POCSAG: the coaster pager
# ---------------------------------------------------------------------------------------------------------
SYNC_WORD = 0x7CD215D8             # the batch sync codeword, from the standard
IDLE_WORD = 0x7A89C197             # what fills a frame with nothing in it
BCH_GEN = 0b11101101001            # BCH(31,21): x^10 + x^9 + x^8 + x^6 + x^5 + x^3 + 1
PREAMBLE_BITS = 576                # 1010... so a receiver can find the bit clock before the first sync
POCSAG_BAUDS = (512, 1200, 2400)
POCSAG_DEV_HZ = 4500.0             # the standard's deviation, and a '1' is the LOWER frequency (see below)
RIC_MAX = (1 << 21) - 1
FUNCTIONS = {0: 'A (often the first button)', 1: 'B', 2: 'C', 3: 'D (often alphanumeric)'}
NUMERIC_MAP = {'0': 0x0, '1': 0x1, '2': 0x2, '3': 0x3, '4': 0x4, '5': 0x5, '6': 0x6, '7': 0x7, '8': 0x8,
               '9': 0x9, 'S': 0xA, 'U': 0xB, ' ': 0xC, '-': 0xD, ']': 0xE, '[': 0xF}


class Refused(Exception):
    """The request does not make a frame this can build. Nothing is synthesised."""


def _np():
    try:
        import numpy as np
    except ImportError:
        raise Refused('numpy is not on this kit, so samples cannot be built')
    return np


# ---------------------------------------------------------------------------------------------------------
def families():
    """What this kit can signal with, for the screen."""
    out = []
    for name in sorted(SELCALL):
        f = SELCALL[name]
        out.append({'key': name, 'name': name, 'kind': 'selcall', 'ms': f['ms'], 'repeat': f['repeat'],
                    'symbols': ''.join(sorted(f['tones'], key=lambda c: '0123456789ABCDEF'.index(c))),
                    'what': 'A %g ms tone for each symbol. A repeated digit goes out as %s, because two '
                            'identical tones in a row cannot be told from one long one.' % (f['ms'], f['repeat']),
                    'checked': 'multimon-ng, which we did not write, reads every one of its sixteen tones back '
                               'in order - and these tables were settled by asking it, tone by tone'})
    out.append({'key': 'DTMF', 'name': 'DTMF', 'kind': 'dtmf', 'ms': DTMF_MS, 'repeat': '',
                'symbols': '0123456789ABCD*#',
                'what': 'The telephone keypad pairs, %g ms a key with a %g ms gap. Used for selective call on '
                        'a lot of commercial radio.' % (DTMF_MS, DTMF_GAP_MS),
                'checked': 'multimon-ng reads the keys back'})
    for b in POCSAG_BAUDS:
        out.append({'key': 'POCSAG%d' % b, 'name': 'POCSAG %d' % b, 'kind': 'pocsag', 'baud': b, 'repeat': '',
                    'symbols': '', 'what': 'A coaster pager: an address up to %d, a function A-D, and text or '
                                           'digits. %d bits a second, %g kHz deviation.'
                                           % (RIC_MAX, b, POCSAG_DEV_HZ / 1000.0),
                    'checked': 'multimon-ng checks the BCH itself and reads the address, the function and the '
                               'message back - a wrong check bit would simply not decode'})
    return out


# ---------------------------------------------------------------------------------------------------------
# selective call
# ---------------------------------------------------------------------------------------------------------
def selcall_symbols(std, digits):
    """The symbols that actually go on air: the repeat symbol in place of any digit sent twice running."""
    f = SELCALL.get(str(std).upper())
    if f is None:
        why = NOT_SHIPPED.get(str(std).upper())
        raise Refused(('%s is not built: %s' % (std, why)) if why else
                      'the families are %s' % ', '.join(sorted(SELCALL)))
    d = str(digits or '').strip().upper()
    if not d:
        raise Refused('there are no digits to send')
    if len(d) > MAX_DIGITS:
        raise Refused('up to %d digits' % MAX_DIGITS)
    bad = [c for c in d if c not in f['tones']]
    if bad:
        raise Refused('%s has no tone for %s - its symbols are %s'
                      % (std, ', '.join(sorted(set(bad))), ''.join(sorted(f['tones']))))
    # The rule is about two identical TONES in a row, so what matters is the last symbol actually sent, not
    # the last digit asked for: 111 goes out as 1, repeat, 1 - the third digit does not follow its own tone.
    out = []
    for c in d:
        out.append(f['repeat'] if (out and c == out[-1]) else c)
    return ''.join(out)


def selcall_audio(std, digits, rate=AUDIO_RATE, amp=0.8, lead_secs=LEAD_SECS):
    """The tone sequence as sound, which is what a radio's microphone input would see."""
    np = _np()
    f = SELCALL[str(std).upper()]
    syms = selcall_symbols(std, digits)
    parts = [np.zeros(int(lead_secs * rate))]
    for c in syms:
        n = int(f['ms'] / 1000.0 * rate)
        t = np.arange(n) / float(rate)
        parts.append(amp * np.sin(2 * np.pi * f['tones'][c] * t))
    parts.append(np.zeros(int(lead_secs * rate)))
    return np.concatenate(parts).astype(np.float32)


def dtmf_audio(keys, rate=AUDIO_RATE, amp=0.4, ms=DTMF_MS, gap_ms=DTMF_GAP_MS, lead_secs=LEAD_SECS):
    """The keypad pairs as sound."""
    np = _np()
    k = str(keys or '').strip().upper()
    if not k:
        raise Refused('there are no keys to send')
    if len(k) > MAX_DIGITS:
        raise Refused('up to %d keys' % MAX_DIGITS)
    bad = [c for c in k if c not in DTMF_KEYS]
    if bad:
        raise Refused('DTMF has no key for %s' % ', '.join(sorted(set(bad))))
    parts = [np.zeros(int(lead_secs * rate))]
    for c in k:
        r, col = DTMF_KEYS[c]
        n = int(ms / 1000.0 * rate)
        t = np.arange(n) / float(rate)
        parts.append(amp * (np.sin(2 * np.pi * DTMF_ROWS[r] * t) + np.sin(2 * np.pi * DTMF_COLS[col] * t)))
        parts.append(np.zeros(int(gap_ms / 1000.0 * rate)))
    parts.append(np.zeros(int(lead_secs * rate)))
    return np.concatenate(parts).astype(np.float32)


def tone_iq(std, digits, rate=None, dev_hz=2500.0, amp=0.9):
    """A selcall sequence frequency-modulated, ready for txlib to send."""
    import txlib
    audio = selcall_audio(std, digits)
    return txlib.fm_iq(audio, AUDIO_RATE, rate=(rate or txlib.DEFAULT_RATE), dev_hz=dev_hz, amp=amp)


def dtmf_iq(keys, rate=None, dev_hz=2500.0, amp=0.9):
    import txlib
    return txlib.fm_iq(dtmf_audio(keys), AUDIO_RATE, rate=(rate or txlib.DEFAULT_RATE), dev_hz=dev_hz, amp=amp)


# ---------------------------------------------------------------------------------------------------------
# POCSAG
# ---------------------------------------------------------------------------------------------------------
def bch(word21):
    """A 21-bit payload as a full 32-bit codeword: ten BCH check bits, then one even parity bit.

    Checked the cheap way before anything else was built: the standard's own sync codeword re-encodes to
    itself, 0x7CD215D8, which it cannot do if the generator or the bit order is wrong.
    """
    v = int(word21) & 0x1FFFFF
    cw = v << 10
    for i in range(30, 9, -1):
        if cw & (1 << i):
            cw ^= BCH_GEN << (i - 10)
    cw = (v << 10) | (cw & 0x3FF)
    return (cw << 1) | (bin(cw).count('1') & 1)


def addr_word(ric, func=3):
    """The address codeword. The RIC's bottom three bits choose the FRAME, not the codeword's contents."""
    r = int(ric)
    if not 0 <= r <= RIC_MAX:
        raise Refused('a pager address is 0 to %d' % RIC_MAX)
    if int(func) not in FUNCTIONS:
        raise Refused('the function is 0 to 3 (A to D)')
    return bch((((r >> 3) & 0x3FFFF) << 2) | (int(func) & 3))


def msg_word(data20):
    """A message codeword: the top bit marks it as a message, then twenty bits of payload."""
    return bch((1 << 20) | (int(data20) & 0xFFFFF))


def alpha_bits(text):
    """Text as 7-bit characters, least significant bit first, padded to a whole codeword.

    A codeword carries twenty bits and a character takes seven, so the last one is nearly always part full and
    the standard pads it. The padding is zero bits, which a decoder renders as a trailing NUL or two - that is
    the protocol showing through, not a fault, and check_pocsag() compares the text without it.
    """
    t = str(text or '')
    if len(t) > MAX_TEXT:
        raise Refused('up to %d characters' % MAX_TEXT)
    out = []
    for ch in t:
        b = ord(ch)
        if b > 0x7F:
            raise Refused('POCSAG text is 7-bit: %r will not go' % ch)
        out += [(b >> i) & 1 for i in range(7)]
    while len(out) % 20:
        out.append(0)
    return out


def numeric_bits(digits):
    """Digits as POCSAG's four-bit codes, least significant bit first, padded with spaces."""
    d = str(digits or '').upper()
    if len(d) > MAX_TEXT:
        raise Refused('up to %d digits' % MAX_TEXT)
    bad = [c for c in d if c not in NUMERIC_MAP]
    if bad:
        raise Refused('a numeric message takes %s, not %s'
                      % (''.join(sorted(NUMERIC_MAP)), ', '.join(sorted(set(bad)))))
    out = []
    for ch in d:
        v = NUMERIC_MAP[ch]
        out += [(v >> i) & 1 for i in range(4)]
    while len(out) % 20:
        out += [(NUMERIC_MAP[' '] >> i) & 1 for i in range(4)]
    return out


def codewords(ric, func=3, bits20=()):
    """The batches: the address in the frame its RIC chooses, the message codewords after it, idle elsewhere."""
    b = list(bits20)
    words = [sum(v << (19 - j) for j, v in enumerate(b[i:i + 20])) for i in range(0, len(b), 20)]
    frame = int(ric) & 7
    slots = [IDLE_WORD] * 16
    slots[frame * 2] = addr_word(ric, func)
    k = frame * 2 + 1
    spill = []
    for w in words:
        if k < 16:
            slots[k] = msg_word(w)
            k += 1
        else:
            spill.append(w)
    out = [SYNC_WORD] + slots
    while spill:
        s = [IDLE_WORD] * 16
        for i, w in enumerate(spill[:16]):
            s[i] = msg_word(w)
        spill = spill[16:]
        out += [SYNC_WORD] + s
    return out


def pocsag_bits(ric, func=3, text=None, digits=None, preamble=PREAMBLE_BITS):
    """The whole bitstream: preamble, then the batches."""
    if text is not None and digits is not None:
        raise Refused('a message is either text or digits, not both')
    payload = alpha_bits(text) if text is not None else (numeric_bits(digits) if digits is not None else [])
    bits = [1, 0] * (int(preamble) // 2)
    for w in codewords(ric, func, payload):
        bits += [(w >> i) & 1 for i in range(31, -1, -1)]
    return bits


def pocsag_audio(bits, baud=1200, rate=AUDIO_RATE, amp=0.8):
    """What an FM receiver's own audio looks like for this bitstream.

    A POCSAG '1' is the LOWER of the two frequencies, so it comes out of a discriminator NEGATIVE. That is not
    a guess: with it the wrong way round multimon-ng decodes nothing at any of the three rates, and with it
    this way it reads the address and the message back at all three.
    """
    np = _np()
    if int(baud) not in POCSAG_BAUDS:
        raise Refused('POCSAG runs at %s bits a second' % ', '.join(str(b) for b in POCSAG_BAUDS))
    spb = float(rate) / float(baud)
    out = np.zeros(int(len(bits) * spb), dtype=np.float32)
    for i, b in enumerate(bits):
        a, z = int(i * spb), int((i + 1) * spb)
        out[a:z] = -amp if b else amp
    return out


def pocsag_iq(bits, baud=1200, rate=None, dev_hz=POCSAG_DEV_HZ, amp=0.9):
    """The real thing: two-level FSK at the standard's deviation, a '1' on the lower frequency."""
    import txlib
    if int(baud) not in POCSAG_BAUDS:
        raise Refused('POCSAG runs at %s bits a second' % ', '.join(str(b) for b in POCSAG_BAUDS))
    flipped = ''.join('0' if b else '1' for b in bits)
    return txlib.fsk_iq(flipped, float(baud), float(dev_hz), rate=(rate or txlib.DEFAULT_RATE), amp=amp)


def to_audio(d, rate_in, rate_out=AUDIO_RATE, frac=0.0):
    """A discriminator output resampled onto the EXACT output grid, with a boxcar first.

    Both halves of this module need the same thing and both were wrong in the same way at first. multimon-ng
    reads raw samples at 22050 and takes no rate argument, so the output has to really be 22050: decimating
    by the nearest whole number leaves a recording at 250 kS/s running 3 % fast, which is a bit of slip inside
    every 32-bit codeword (POCSAG decoded nothing) and enough to lose tones out of a sequence. And a bare
    resample is a pick-every-nth with everything above half the output rate folded back in, which read CCIR's
    1234 as 12 - hence the boxcar. Returns the samples and where the next chunk should start.
    """
    np = _np()
    ratio = float(rate_in) / float(rate_out)
    if ratio < 1.0:
        raise Refused('%d samples a second is below the %d this reads' % (rate_in, rate_out))
    wide = max(1, int(ratio))
    if wide > 1:
        d = np.convolve(d, np.ones(wide) / wide, mode='same')
    if len(d) < 2:
        return np.zeros(0, dtype=np.float32), frac - max(0, len(d) - 1)
    want = np.arange(frac, len(d) - 1, ratio)
    nxt = (want[-1] + ratio - (len(d) - 1)) if len(want) else (frac - (len(d) - 1))
    return np.interp(want, np.arange(len(d)), d).astype(np.float32), nxt


def fm_demod(iq, rate, out_rate=AUDIO_RATE):
    """Our own discriminator, so a built I/Q burst can be handed to the reference decoder as audio."""
    np = _np()
    a = np.asarray(iq)
    if len(a) < 3:
        raise Refused('there is nothing to demodulate')
    au, _ = to_audio(np.angle(a[1:] * np.conj(a[:-1])), rate, out_rate)
    if not len(au):
        raise Refused('there is nothing to demodulate')
    peak = float(np.max(np.abs(au))) or 1.0
    return (au / peak * 0.8).astype(np.float32)


# ---------------------------------------------------------------------------------------------------------
# the check: a decoder we did not write, reading our own samples
# ---------------------------------------------------------------------------------------------------------
def have_multimon():
    from shutil import which
    return bool(which(MULTIMON))


def read_back(audio, demods, rate=AUDIO_RATE, timeout=120):
    """Hand samples to multimon-ng and return what it printed, line by line."""
    np = _np()
    if not have_multimon():
        raise Refused('multimon-ng is not on this kit, so a sequence cannot be checked')
    d = tempfile.mkdtemp(prefix='digi-sig-')
    try:
        p = os.path.join(d, 'a.raw')
        (np.clip(np.asarray(audio, dtype='float64'), -1, 1) * 32767).astype('<i2').tofile(p)
        cmd = [MULTIMON, '-t', 'raw', '-q', '-c']
        for x in demods:
            cmd += ['-a', x]
        try:
            r = subprocess.run(cmd + [p], capture_output=True, text=True, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise Refused('multimon-ng did not run: %s' % str(exc)[:60])
        return [ln.strip() for ln in ((r.stdout or '') + '\n' + (r.stderr or '')).splitlines() if ln.strip()]
    finally:
        import shutil
        shutil.rmtree(d, ignore_errors=True)


def check_selcall(std, digits):
    """Build the sequence, read it back with multimon-ng, and say whether the symbols match."""
    name = str(std).upper()
    want = selcall_symbols(name, digits)
    lines = read_back(selcall_audio(name, digits), [name])
    got = ''.join(re.sub(r'^%s:\s*' % re.escape(name), '', ln) for ln in lines if ln.startswith(name + ':'))
    got = got.replace(' ', '')
    return {'standard': name, 'digits': str(digits).upper(), 'on_air': want, 'read': got,
            'match': got == want, 'lines': lines[:6], 'ran': True}


def check_dtmf(keys):
    k = str(keys or '').strip().upper()
    dtmf_audio(k)                                 # refuse a bad key before running anything
    lines = read_back(dtmf_audio(k), ['DTMF'])
    got = ''.join(ln.split(':', 1)[1].strip() for ln in lines if ln.startswith('DTMF:'))
    return {'standard': 'DTMF', 'digits': k, 'on_air': k, 'read': got, 'match': got == k,
            'lines': lines[:6], 'ran': True}


def check_pocsag(ric, func=3, text=None, digits=None, baud=1200, from_iq=False):
    """Build a pager message and let multimon-ng - which checks the BCH itself - read it back.

    `from_iq` runs it the long way: build the real FSK samples, demodulate them with our own discriminator,
    and decode THAT. It is the same thing the radio would do, so it proves the modulation and not only the
    codewords.
    """
    bits = pocsag_bits(ric, func, text=text, digits=digits)
    if from_iq:
        import txlib
        iq = pocsag_iq(bits, baud=baud, rate=txlib.DEFAULT_RATE)
        audio = fm_demod(iq, txlib.DEFAULT_RATE)
    else:
        audio = pocsag_audio(bits, baud=baud)
    lines = read_back(audio, ['POCSAG%d' % int(baud)])
    want_addr = str(int(ric))
    body = str(text if text is not None else (digits if digits is not None else ''))
    hit = None
    for ln in lines:
        if 'Address:' in ln and want_addr in ln:
            hit = ln
            break
    said = ''
    if hit:
        m = re.search(r'(?:Alpha|Numeric):\s*(.*)$', hit)
        said = (m.group(1).strip() if m else '')
    # the last codeword's zero padding comes out as a trailing NUL or two: protocol, not fault (see alpha_bits)
    clean = re.sub(r'(?:<(?:NUL|ETX|EOT|DEL)>)+$', '', said).strip()
    return {'standard': 'POCSAG%d' % int(baud), 'address': int(ric), 'function': int(func),
            'message': body, 'read': clean, 'read_raw': said, 'padding': said != clean,
            'from_iq': bool(from_iq),
            'match': bool(hit) and (clean == body.strip() if body else True),
            'lines': lines[:6], 'ran': True}


def words(r):
    """One line for the screen."""
    if not r or not r.get('ran'):
        return 'nothing came back'
    if r.get('standard', '').startswith('POCSAG'):
        if r.get('match'):
            return ('multimon-ng read it back%s: address %s, %s%s'
                    % (' after a real demodulation' if r.get('from_iq') else '', r['address'],
                       ('%r' % r['read']) if r.get('read') else 'no message',
                       ' (plus the last codeword\'s padding)' if r.get('padding') else ''))
        return ('multimon-ng did NOT read it back as built (wanted address %s %r, got %s)'
                % (r.get('address'), r.get('message'), r.get('lines') or 'nothing'))
    if r.get('match'):
        extra = (' (a repeated digit goes out as the repeat tone, so %s is on air as %s)'
                 % (r['digits'], r['on_air'])) if r.get('on_air') != r.get('digits') else ''
        return 'multimon-ng read back %s exactly%s' % (r['on_air'], extra)
    return ('multimon-ng read %s, not the %s we built'
            % (r.get('read') or 'nothing', r.get('on_air')))


# ---------------------------------------------------------------------------------------------------------
# the receive half: what is in a recording
# ---------------------------------------------------------------------------------------------------------
# stephenbuildsstuff's lift of the pager rule covers receive as well as transmit, and receive is the half that earns its
# keep at a venue: record thirty seconds on the system's frequency and find out whether the transmitter is
# alive and what it is saying. There is no new radio plumbing here on purpose - it reads a recording the
# operator already made with Listen > Record I/Q, the same door job 399 opened for remotes. The same audio
# carries selective call and DTMF, so those are read out of it in the same pass for nothing.
RX_PAGER = ('POCSAG512', 'POCSAG1200', 'POCSAG2400')
RX_FLEX = ('FLEX', 'FLEX_NEXT')    # job 412: stephenbuildsstuff lifted the FLEX bar on 1 Dec 2026 - see the top of this
                                   # file for what he was told first, because FLEX decodes message TEXT
RX_ALERT = ('EAS',)                # SAME alert headers off NOAA weather radio: a public broadcast, receive
                                   # only. SAME *transmit* stays on the not-built list and always will.
RX_TONE = ('DTMF', 'ZVEI1', 'ZVEI2', 'ZVEI3', 'DZVEI', 'CCIR', 'EEA', 'EIA')
RX_DEMODS = RX_PAGER + RX_FLEX + RX_ALERT + RX_TONE
RX_MAX_SECS = 180.0
CHUNK = 1 << 20
RX_DEV_HZ = 5000.0                 # the deviation a narrow-FM channel is built around: scale to this, not to
                                   # whatever the loudest thing in the recording happens to be
RX_TONE_GAIN = 2.0                 # selcall sits around 2.5 kHz deviation, half the pager file's reference
RE_POCSAG = re.compile(r'^(POCSAG\d+):\s*Address:\s*(\d+)\s*Function:\s*(\d+)(?:\s*(Alpha|Numeric):\s*(.*))?$')
RE_TONES = re.compile(r'^(DTMF|ZVEI[123]|DZVEI|CCIR|EEA|EIA):\s*(.+)$')
# FLEX comes out of multimon-ng as one line a message, and the header in front of the capcode has a varying
# number of fields - a timestamp that may be absent, the rate/phase, a frame number. Counting columns got it
# wrong for all three shapes, so the line is anchored on the BRACKETED capcode, which is always there, and
# whatever precedes it is kept whole rather than silently dropped.
RE_FLEX = re.compile(r'^(FLEX(?:_NEXT)?):\s*(.*?)\[(\d+)\]\s*(\S+)?\s*(.*)$')
RE_EAS = re.compile(r'^(EAS):\s*(.+)$')

# ------------------------------------------------------------------- two-tone sequential paging, our own
# multimon-ng has no decoder for it, so this one is ours. It reports the two tones it MEASURED and how long
# each lasted, and stops there: which pager a given pair belongs to is set by that system's own programming,
# the same stance mdc.py takes with its op and arg bytes. No invented tone chart anywhere in this.
TT_LOW_HZ = 250.0                  # the band two-tone paging lives in
TT_HIGH_HZ = 3000.0
TT_WIN = 0.050                     # the window a tone is measured over
TT_HOP = 0.025
TT_PURITY = 0.55                   # how much of the window's energy must sit at the peak to count as a tone
TT_DRIFT = 0.03                    # how far the measured frequency may wander inside one run
TT_MIN_RUN = 0.12                  # shorter than this is not a paging tone
TT_A_SECS = (0.3, 2.0)             # the first tone of a pair: the standard is about one second
TT_B_SECS = (1.0, 8.0)             # the second: about three
TT_GAP = 0.35                      # the most silence allowed between the two and still be one page


def tone_runs(audio, rate, lo=TT_LOW_HZ, hi=TT_HIGH_HZ):
    """Every stretch of steady single tone in the audio: its frequency, when it started and how long.

    A paging tone is one frequency held for a long time, which is exactly what a short window's spectrum
    shows as a single dominant peak. Windows whose peak agrees within a few per cent are joined into a run.
    """
    np = _np()
    a = np.asarray(audio, dtype=np.float64)
    n = int(TT_WIN * rate)
    hop = max(1, int(TT_HOP * rate))
    if len(a) < n * 2:
        return []
    win = np.hanning(n)
    freqs = np.fft.rfftfreq(n, 1.0 / float(rate))
    band = (freqs >= lo) & (freqs <= hi)
    runs, cur = [], None
    for start in range(0, len(a) - n, hop):
        seg = a[start:start + n]
        sp = np.abs(np.fft.rfft(seg * win)) ** 2
        tot = float(sp[band].sum()) + 1e-20
        k = int(np.argmax(np.where(band, sp, 0.0)))
        # the peak plus its two neighbours, so a tone between bins is not punished for it
        peak = float(sp[max(0, k - 1):k + 2].sum())
        # Interpolate the peak instead of taking the bin's own frequency. A 50 ms window has 20 Hz bins, so
        # the bin alone is about 1 % out - and adjacent tones on these systems are only about 3 % apart, so
        # 1 % is not enough to tell one from its neighbour. Fitting a parabola through the three bins in dB
        # gets it to a fraction of a per cent at no cost.
        f = float(freqs[k])
        if 0 < k < len(sp) - 1:
            lo_, mid_, hi_ = (np.log(max(sp[k - 1], 1e-30)), np.log(max(sp[k], 1e-30)),
                              np.log(max(sp[k + 1], 1e-30)))
            den = lo_ - 2.0 * mid_ + hi_
            if den != 0:
                shift = 0.5 * (lo_ - hi_) / den
                if abs(shift) <= 1.0:
                    f += shift * (freqs[1] - freqs[0])
        strong = peak / tot >= TT_PURITY and float(np.sqrt(np.mean(seg ** 2))) > 0.01
        if strong and cur is not None and abs(f - cur['hz']) <= TT_DRIFT * cur['hz']:
            cur['n'] += 1
            cur['sum'] += f
            cur['hz'] = cur['sum'] / cur['n']
            cur['end'] = (start + n) / float(rate)
        elif strong:
            if cur is not None and cur['end'] - cur['at'] >= TT_MIN_RUN:
                runs.append(cur)
            cur = {'hz': f, 'sum': f, 'n': 1, 'at': start / float(rate), 'end': (start + n) / float(rate)}
        else:
            if cur is not None and cur['end'] - cur['at'] >= TT_MIN_RUN:
                runs.append(cur)
            cur = None
    if cur is not None and cur['end'] - cur['at'] >= TT_MIN_RUN:
        runs.append(cur)
    return [{'hz': round(r['hz'], 1), 'at': round(r['at'], 2), 'secs': round(r['end'] - r['at'], 2)}
            for r in runs]


def two_tone_in(audio, rate):
    """Two-tone sequential pages: a short tone, then a longer one on a different frequency.

    A single long tone on its own is reported too - that is how an all-call or a group call goes out on
    these systems - rather than thrown away for not being a pair.
    """
    runs = tone_runs(audio, rate)
    out, used = [], set()
    for i in range(len(runs) - 1):
        if i in used:
            continue
        a, b = runs[i], runs[i + 1]
        gap = b['at'] - (a['at'] + a['secs'])
        if (TT_A_SECS[0] <= a['secs'] <= TT_A_SECS[1] and TT_B_SECS[0] <= b['secs'] <= TT_B_SECS[1]
                and 0 <= gap <= TT_GAP and abs(a['hz'] - b['hz']) > TT_DRIFT * a['hz']):
            out.append({'kind': 'pair', 'a_hz': a['hz'], 'b_hz': b['hz'], 'a_secs': a['secs'],
                        'b_secs': b['secs'], 'at': a['at'], 'gap': round(gap, 2)})
            used.add(i)
            used.add(i + 1)
    for i, r in enumerate(runs):
        if i not in used and r['secs'] >= TT_B_SECS[0]:
            out.append({'kind': 'long', 'a_hz': r['hz'], 'b_hz': None, 'a_secs': r['secs'],
                        'b_secs': None, 'at': r['at'], 'gap': None})
    return sorted(out, key=lambda x: x['at'])[:20]


def two_tone_words(t):
    """One line a person can read, with no claim about which pager it is."""
    if t['kind'] == 'long':
        return '%.1f Hz held %.2f s (a single long tone - an all-call on these systems)' % (t['a_hz'],
                                                                                            t['a_secs'])
    return ('%.1f Hz for %.2f s, then %.1f Hz for %.2f s'
            % (t['a_hz'], t['a_secs'], t['b_hz'], t['b_secs']))


def demod_recording(path, out_dir, rate_out=AUDIO_RATE, max_secs=RX_MAX_SECS):
    """A raw I/Q recording frequency-demodulated into one audio file, a megabyte of samples at a time.

    A three-minute recording at a megasample a second is 180 million complex samples; it is read and
    demodulated in chunks so the kit never holds more than one of them, and the phase is carried across the
    boundary so no bit is lost at a join.

    THE RATE HAS TO BE EXACT. multimon-ng reads raw samples at 22050 and takes no rate argument, so the output
    must really be 22050 - decimating by the nearest whole number is not good enough and was the first thing
    that went wrong here: a recording at 250 kS/s decimated by 11 comes out 3 % fast, which is a bit of slip
    inside every 32-bit codeword, and POCSAG decoded nothing at all. Resampling onto the exact grid, carrying
    the fractional position across each chunk boundary, fixed it.
    """
    import wave
    np = _np()
    with wave.open(str(path), 'rb') as w:
        ch, sw, rate, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        if ch != 2 or sw != 2:
            raise Refused('this needs a raw I/Q recording (2 channels, 16-bit); that one is %d channel%s, '
                          '%d-bit' % (ch, '' if ch == 1 else 's', sw * 8))
        secs = n / float(rate or 1)
        if secs > max_secs:
            raise Refused('that recording is %.0f s; this reads up to %.0f s' % (secs, max_secs))
        if float(rate) < float(rate_out):
            raise Refused('that recording is %d samples a second, which is below the %d this reads'
                          % (rate, rate_out))
        # TWO files, at TWO fixed gains, and no peak tracking at all. Scaling to the loudest thing in the
        # recording was wrong twice over: a pager burst at 4.5 kHz deviation sets the level and leaves a
        # 2.5 kHz tone sequence at under half scale (54321 read as 54), and scaling it back up by four CLIPS
        # the tones into squares, which reads no better. So each file has a gain set by what it is looking
        # for: 5 kHz deviation is full scale for the pager file, 2.5 kHz for the tone file. The pager bursts
        # clip in the tone file, which costs nothing because the pager pass does not use it.
        gain = 0.8 / (2 * 3.141592653589793 * RX_DEV_HZ / float(rate))
        out = os.path.join(out_dir, 'audio.raw')
        hot = os.path.join(out_dir, 'audio-hot.raw')
        last, frac = None, 0.0
        with open(out, 'wb') as fh, open(hot, 'wb') as fh2:
            left = n
            while left > 0:
                take = min(left, CHUNK)
                raw = w.readframes(take)
                if not raw:
                    break
                a = np.frombuffer(raw, dtype='<i2').astype(np.float32)
                iq = (a[0::2] + 1j * a[1::2]) / 32768.0
                if last is not None:
                    iq = np.concatenate(([last], iq))
                last = iq[-1]
                d = np.angle(iq[1:] * np.conj(iq[:-1]))
                if len(d) < 2:
                    left -= take
                    continue
                au, frac = to_audio(d, rate, rate_out, frac)
                if not len(au):
                    left -= take
                    continue
                (np.clip(au * gain, -1, 1) * 32767).astype('<i2').tofile(fh)
                (np.clip(au * gain * RX_TONE_GAIN, -1, 1) * 32767).astype('<i2').tofile(fh2)
                left -= take
        return {'path': out, 'hot': hot, 'rate': int(rate_out), 'secs': round(secs, 2),
                'sample_rate': int(rate)}


def signals_in(path, timeout=300, also=None):
    """Every pager address and tone sequence in a recording, with the demodulators that found them.

    also, if given, is called with the demodulation info BEFORE the temporary audio is thrown away, and
    whatever it returns comes back under 'also'. That exists for one reason: turning a megasample recording
    into audio is the expensive half of this, and something else that wants the same audio - MDC-1200, in
    job 408 - should not pay for it twice. If it raises, the message comes back under 'also_err' rather than
    being swallowed: a silent empty list is exactly how job 408's first attempt at this failed its own test.
    """
    import shutil
    if not os.path.isfile(str(path)):
        raise Refused('there is no such recording')
    if not have_multimon():
        raise Refused('multimon-ng is not on this kit, so a recording cannot be read for pagers')
    d = tempfile.mkdtemp(prefix='digi-sigrx-')
    try:
        info = demod_recording(path, d)
        # TWO passes, not one. Run all eleven decoders together and a strong pager burst earlier in the
        # recording stops the tone decoders finding a sequence later in it - measured, not guessed. They cost
        # a second each over the same file, so they get a pass apiece.
        text = ''
        # One pass per TONE family, and one for the three pager rates together. The pager decoders do not
        # interfere with each other (two messages at different rates come out of a single pass), but the tone
        # decoders do: run all eight at once and they truncate each other's sequences - 54321 comes back as
        # 543. Separately they each read it whole. The pager pass uses the file scaled for 5 kHz deviation,
        # the tone passes the hotter one.
        # FLEX and the SAME alert headers go on the 5 kHz-scaled file with the pagers: all three are wide
        # data on a narrow-FM channel. The tone families stay on the hotter one, one pass each.
        groups = ([(RX_PAGER, 'path'), (RX_FLEX, 'path'), (RX_ALERT, 'path')]
                  + [((t,), 'hot') for t in RX_TONE])
        for group, which in groups:
            cmd = [MULTIMON, '-t', 'raw', '-q', '-c']
            for x in group:
                cmd += ['-a', x]
            try:
                r = subprocess.run(cmd + [info[which]], capture_output=True, text=True, timeout=timeout)
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise Refused('multimon-ng did not finish: %s' % str(exc)[:60])
            text += (r.stdout or '') + '\n' + (r.stderr or '') + '\n'
        pagers, tones, flex, alerts, seen = [], [], [], [], set()
        # Several demodulators write to the same stream and do not always end a line, so the text is split on
        # the next decoder's own prefix rather than on newlines - otherwise one message swallows the next.
        PREFIX = re.compile(r'(?=(?:%s):)' % '|'.join(RX_DEMODS))
        for ln in PREFIX.split(text):
            ln = ln.strip()
            m = RE_POCSAG.match(ln)
            if m:
                row = {'standard': m.group(1), 'address': int(m.group(2)), 'function': int(m.group(3)),
                       'kind': (m.group(4) or '').lower(), 'message': (m.group(5) or '').strip()}
                key = (row['standard'], row['address'], row['message'])
                if key in seen:
                    for p in pagers:
                        if (p['standard'], p['address'], p['message']) == key:
                            p['count'] += 1
                            break
                    continue
                seen.add(key)
                row['count'] = 1
                pagers.append(row)
                continue
            m = RE_FLEX.match(ln)
            if m:
                flex.append({'standard': m.group(1), 'header': (m.group(2) or '').strip()[:60],
                             'capcode': int(m.group(3)), 'kind': (m.group(4) or '').strip(),
                             'message': (m.group(5) or '').strip()[:200]})
                continue
            m = RE_EAS.match(ln)
            if m:
                alerts.append({'standard': m.group(1), 'text': m.group(2).strip()[:200]})
                continue
            m = RE_TONES.match(ln)
            if m:
                tones.append({'standard': m.group(1), 'digits': m.group(2).strip()})
        # two-tone sequential paging, measured by us because nothing here decodes it
        twotone = []
        try:
            np = _np()
            raw = np.fromfile(info['hot'], dtype='<i2').astype(np.float64) / 32768.0
            twotone = two_tone_in(raw, AUDIO_RATE)
        except Exception:
            twotone = []
        extra, extra_err = None, ''
        if also is not None:
            try:
                extra = also(info)
            except Exception as exc:
                extra_err = '%s: %s' % (type(exc).__name__, str(exc)[:90])
        return {'file': {'name': os.path.basename(str(path)), 'secs': info['secs'],
                         'sample_rate': info['sample_rate']},
                'pagers': pagers[:40], 'tones': group_tones(tones)[:40], 'also': extra,
                'flex': flex[:40], 'alerts': alerts[:20], 'twotone': twotone,
                'also_err': extra_err,
                'summary': rx_words(info, pagers, group_tones(tones), flex, alerts, twotone)}
    finally:
        shutil.rmtree(d, ignore_errors=True)
def group_tones(tones):
    """One row per sequence heard, naming every standard that read it that way.

    The ZVEI families share their digit tones, so one burst is reported by three or four decoders at once -
    and DZVEI, whose table is shifted, reads the same tones as different digits. Hiding that would be a lie
    about what is on the air, so the row carries every reading and the operator picks the family their radios
    use. Single symbols are dropped: at eleven decoders running at once they are mostly each other's noise.
    """
    by = {}
    for t in tones:
        d = str(t.get('digits') or '').strip()
        if len(d) < 2:
            continue
        by.setdefault(d, []).append(t['standard'])
    out = [{'digits': d, 'standards': sorted(set(v)), 'count': len(v)} for d, v in by.items()]
    return sorted(out, key=lambda r: (-len(r['digits']), r['digits']))


def rx_words(info, pagers, tones, flex=(), alerts=(), twotone=()):
    """One line for the screen."""
    parts = ['%.1f s of samples' % info['secs']]
    if pagers:
        who = sorted({p['address'] for p in pagers})
        parts.append('%d pager message%s to %d address%s (%s)'
                     % (len(pagers), '' if len(pagers) == 1 else 's', len(who),
                        '' if len(who) == 1 else 'es', ', '.join(str(a) for a in who[:5])))
    if tones:
        parts.append('%d tone sequence%s (%s)'
                     % (len(tones), '' if len(tones) == 1 else 's',
                        ', '.join(t['digits'] for t in tones[:4])))
    if flex:
        who = sorted({f['capcode'] for f in flex})
        parts.append('%d FLEX message%s to %d capcode%s (%s)'
                     % (len(flex), '' if len(flex) == 1 else 's', len(who),
                        '' if len(who) == 1 else 's', ', '.join(str(a) for a in who[:4])))
    if twotone:
        pairs = sum(1 for t in twotone if t['kind'] == 'pair')
        parts.append('%d two-tone page%s%s' % (pairs, '' if pairs == 1 else 's',
                                               (' and %d long tone' % (len(twotone) - pairs))
                                               if len(twotone) - pairs else ''))
    if alerts:
        parts.append('%d SAME alert header%s' % (len(alerts), '' if len(alerts) == 1 else 's'))
    if not (pagers or tones or flex or alerts or twotone):
        parts.append('nothing in it: no pager traffic, no tone sequences, no FLEX and no alert headers')
    return ' · '.join(parts)
