# SPDX-License-Identifier: GPL-3.0-or-later
"""mdc: MDC-1200 - calling ONE two-way radio by number, and reading the number off the air.

WHAT THIS IS FOR. Motorola's MDC-1200 is the short data burst a commercial two-way radio sends at the front
of a transmission: the unit's own number (a "PTT ID"), a radio check, an emergency. It is on the radios in
venues, warehouses, schools and plant all over Texas, and it is the one signalling format a technician here
is most likely to need to see. Receiving it tells you which handset keyed up; sending it lets you prove a
dispatch console's ID display works without borrowing somebody's radio.

WHY IT WAS NOT HERE UNTIL NOW, AND WHAT CHANGED. signalling.py said, correctly at the time, that MDC-1200
could not ship: it is proprietary, there is no published frame specification, and the rule in brands.py is
that a device family ships only when the frame is reproduced from a stated protocol AND checked against
something the source published. On 1 December 2026 stephenbuildsstuff lifted the first half of that for anything with no
published spec - "reverse engineer anything" - on the build box. The second half is untouched, and this
module meets it: every claim below was MEASURED off a reference implementation this project did not write
(atmatthewat/mdc-encode-decode, GPL-2), used strictly as a black box - its encoder as a signal source, its
decoder as an oracle. Its algorithm source was deliberately not read, so what is here is our own account of
the format, arrived at by measurement, which is the whole point of keeping Spectral Spectral.

WHAT WAS MEASURED, in the order it was found:

  * MODULATION. 1200 bits a second, two audio tones with continuous phase: a 1 is 1800 Hz, a 0 is 1200 Hz.
    It rides in the voice audio of an ordinary FM channel, so transmitting it is audio into the modulator.
  * FRAMING. 55 bit-times of steady 1 (the preamble), then a 40-bit sync word 0xC246DFB32C, then one block
    of 112 bits. The reference encoder's "extra preamble" argument adds 8 bit-times per unit, which is where
    the 8 came from. A double packet is a SECOND 112-bit block immediately after the first, with no second
    sync word.
  * THE BLOCK. Each block carries FOUR BYTES and is an affine function of them over GF(2) - proved, not
    assumed, by predicting held-out frames bit-for-bit from 33 measurements. First block: op, arg, unit ID
    high byte, unit ID low byte. Second block: the four extra bytes. Bits within a byte go in least
    significant first.
  * ONE CODE, NOT TWO. The second block's generator turned out to be the first block's with its last two
    input bytes swapped, and the two baselines differ in exactly ONE bit - position 1, where a block marker
    is XORed into a bit that carries code content as well. So there is a single (112, 32) binary code here,
    used twice.
  * BIT 0 IS A PARITY BIT. The first bit of a block is the parity of the block before it (inverted). In the
    first block there is nothing before it, so it is a constant. This was the last bit to fall into place and
    the one that showed up a bug in our own demodulator first.
  * WHAT IT CORRECTS. The code has 80 parity checks over 112 bits, and the smallest difference found between
    two valid frames is 21 bits, so in principle up to 10 wrong bits can be put right. The decoder here
    reaches that: it takes its 32 equations from the bits the demodulator was most confident about, solves,
    re-encodes, and - if anything is left over - treats the positions that disagree as the likely errors and
    solves again from elsewhere. Measured on 60 frames at each count, with the errors forced into bits the
    demodulator was certain of, which is the hardest way to do it: 0, 5, 8 and 10 wrong bits all read back
    perfectly, 11 sometimes, 12 and beyond never. And beyond its reach it goes QUIET rather than guessing -
    over 250 frames with 11 to 25 bits broken it never once reported the wrong unit. In actual noise it
    reads every frame down to about 3 dB and nearly all of them at 0 dB.

WHAT THE STRUCTURE IS NOT. The code is not cyclic and has no shift structure at any stride, so it is carried
here as the measured 32x112 generator rather than as a generator polynomial. It does have real structure: the
frame is 14 bytes, every low-weight parity check lives inside one bit-position-mod-8 class, and successive
bits of the same input byte move the codeword along by whole bytes. That was as far as factoring got in a
bounded effort, and shipping an opaque-but-exact matrix with this account of where it came from is the honest
option - not a guessed polynomial that happens to fit.

HOW IT IS CHECKED. Both directions, against the implementation we did not write:

  * our frames against theirs: 20 single packets and 20 double packets, random op/arg/unit/extras and
    varying preamble, reproduced BIT FOR BIT;
  * their audio through our decoder: read back exactly, including the parity bit;
  * our audio through their decoder: read back exactly.

On the kit, where that reference does not exist, the self-check is the closed loop through the actual signal -
build, modulate, demodulate, decode, compare - plus injected bit errors to show the correction is real.

WHAT THIS IS NOT FOR. The op and arg bytes mean whatever the radios in front of you are programmed to mean;
this module carries no table of invented opcodes. It sends a burst to prove equipment, on stephenbuildsstuff's own hand,
under the same transmit rules as everything else in this stack.
"""
import os
import struct


class Refused(Exception):
    """Something this module will not do, with the reason in the message."""


def _np():
    try:
        import numpy as np
    except ImportError:
        raise Refused('numpy is not on this kit, so samples cannot be built')
    return np


# --------------------------------------------------------------------------------------------- the format
BAUD = 1200.0
TONE_0 = 1200.0                    # a 0 is the lower tone
TONE_1 = 1800.0                    # a 1 is the upper tone
SYNC = '1100001001000110110111111011001100101100'       # 0xC246DFB32C, 40 bits
PREAMBLE_BITS = 55                 # with the reference encoder's extra preamble set to zero
PREAMBLE_STEP = 8                  # each unit of extra preamble adds this many bit-times
BLOCK = 112                        # bits in one block
AUDIO_RATE = 48000                 # audio modes are built at 48 kS/s, not at a megasample (job 404)
DEV_HZ = 2500.0                    # narrow-FM deviation for the audio when it goes out as I/Q
MAX_PREAMBLE = 40                  # a bounded burst: this is already a third of a second of preamble
MAX_SECS = 180.0                   # the longest recording this will read
DMIN = 21                          # smallest difference found between two valid frames
CORRECTS = (DMIN - 1) // 2         # so this many wrong bits can be put right

# The measured generator: 32 rows of 112 bits, one per input bit (byte 0 bit 0 first, least significant
# first within each byte), and the baseline a frame carries with every input bit clear.
_ROWS_HEX = (
    '62e18283c2e28003050486648065', '0032e2e18283c2e2800305048664',
    '03324032e2e18283c2e280030504', '028243324032e2e18283c2e28003',
    '0000c0000331403364e742830367', '01b2828280030330c635a4e78306',
    '01824330c2818002853606356562', '32b141824330c281800285360635',
    '031ab2b141824330c28180028536', '029b031ab2b141824330c2818002',
    '000000194319b2b0c78483300304', '0182400000194319b2b0c7848330',
    '0199430000030018c51f72b00601', '0301831b03030002861e051fb335',
    '199a8301831b03030002861e051f', '028fd99a8301831b03030002861e',
    '03024006c1860c0f0505030c0006', '000303024006c1860c0f0505030c',
    '0186000303024006c1860c0f0505', '02828186000303024006c1860c0f',
    '0606c000c1850002850480060003', '00018606c000c185000285048006',
    '000300018606c000c18500028504', '0282400300018606c000c1850002',
    '030f028fd99a8301831b03030002', '0001430f028fd99a8301831b0303',
    '01818001430f028fd99a8301831b', '018d81818001430f028fd99a8301',
    '0181830fc1828000c509c28f181f', '0c0e8303c30cc18306060509030a',
    '01850c0e8303c30cc18306060509', '028481850c0e8303c30cc1830606',
)
_BASE_HEX = '4280c280028302800486c4860501'

ROWS = tuple(int(h, 16) for h in _ROWS_HEX)
BASE_FIRST = int(_BASE_HEX, 16)                 # the first block's baseline
MARKER = 1 << (BLOCK - 1 - 1)                   # bit 1: set in the first block, clear in the second
BASE_SECOND = BASE_FIRST & ~MARKER
PARITY_BIT = 1 << (BLOCK - 1)                   # bit 0: the parity of the block before this one

# Which of the four bytes each input bit belongs to, per block. The second block's own generator was the
# first's with the bytes permuted, so the permutation lives here instead of a second matrix.
_ORDER_FIRST = tuple(range(32))                                 # op, arg, unit high, unit low
_ORDER_SECOND = tuple(list(range(0, 16)) + list(range(24, 32)) + list(range(16, 24)))

# Column p as a 32-bit mask of the input bits that reach it: used to solve, built once.
COLS = tuple(
    sum(1 << i for i in range(32) if (ROWS[i] >> (BLOCK - 1 - p)) & 1)
    for p in range(BLOCK)
)
FREE = tuple(p for p in range(BLOCK) if COLS[p])        # bit 0 carries no input, so it is not an equation


# ----------------------------------------------------------------------------------------- building a frame
def check_unit(uid):
    """A unit ID is four digits on the radio's display, which is 16 bits here."""
    n = int(uid)
    if not 0 <= n <= 0xFFFF:
        raise Refused('a unit ID is 0 to 65535 (four hex digits on the radio), not %r' % (uid,))
    return n


def check_byte(v, what):
    n = int(v)
    if not 0 <= n <= 0xFF:
        raise Refused('%s is one byte, 0 to 255, not %r' % (what, v))
    return n


def payload_bytes(op, arg, uid):
    """The first block's four bytes: op, arg, then the unit ID LOW byte and high byte - that order was
    measured, and getting it the other way round is the first thing that went wrong here."""
    op = check_byte(op, 'the op')
    arg = check_byte(arg, 'the arg')
    uid = check_unit(uid)
    return (op, arg, uid & 0xFF, (uid >> 8) & 0xFF)


def _inputs(four, order):
    """The 32 input bits as one integer, least significant bit of each byte first."""
    v = 0
    for k in range(32):
        if (four[order[k] // 8] >> (order[k] % 8)) & 1:
            v |= 1 << k
    return v


def block(four, first=True, prev_bits=None):
    """One 112-bit block over four bytes, as a string of '0' and '1'.

    first chooses the block marker. prev_bits is the block before this one, whose parity goes in bit 0;
    the first block has nothing before it and keeps the measured constant.
    """
    if len(four) != 4:
        raise Refused('a block carries exactly four bytes, not %d' % len(four))
    four = tuple(check_byte(b, 'a block byte') for b in four)
    order = _ORDER_FIRST if first else _ORDER_SECOND
    v = _inputs(four, order)
    out = BASE_FIRST if first else BASE_SECOND
    for i in range(32):
        if (v >> i) & 1:
            out ^= ROWS[i]
    if prev_bits is not None:
        out &= ~PARITY_BIT
        if (sum(1 for c in prev_bits if c == '1') + 1) % 2:
            out |= PARITY_BIT
    return format(out, '0%db' % BLOCK)


def frame_bits(op, arg, uid, extra=None, preamble=0):
    """A whole frame: preamble, sync word, one block, and a second block if there are extra bytes."""
    pre = int(preamble)
    if not 0 <= pre <= MAX_PREAMBLE:
        raise Refused('extra preamble is 0 to %d units of 8 bit-times, not %r' % (MAX_PREAMBLE, preamble))
    b1 = block(payload_bytes(op, arg, uid), first=True)
    out = '1' * (PREAMBLE_BITS + PREAMBLE_STEP * pre) + SYNC + b1
    if extra is not None:
        ex = tuple(check_byte(b, 'an extra byte') for b in extra)
        if len(ex) != 4:
            raise Refused('a double packet carries exactly four extra bytes, not %d' % len(ex))
        out += block(ex, first=False, prev_bits=b1)
    return out


def frame_secs(bits):
    return len(bits) / BAUD


# --------------------------------------------------------------------------------------------------- audio
def audio(bits, rate=AUDIO_RATE, amp=0.8):
    """The two tones with continuous phase, which is what the radio's own modulator sees.

    The bit boundaries are kept on a float running position and rounded once each, for the reason job 404
    found the hard way: rounding every segment's length on its own drifts by hundreds of samples over a long
    signal and nothing reads it back.
    """
    np = _np()
    import txlib
    spb = float(rate) / BAUD
    n = int(round(len(bits) * spb))
    txlib.check_size(n, 'that burst')
    f = np.empty(n, dtype=np.float64)
    pos = 0.0
    for i, b in enumerate(bits):
        a = int(round(pos))
        pos += spb
        z = min(int(round(pos)), n)
        if z > a:
            f[a:z] = TONE_1 if b == '1' else TONE_0
    ph = np.cumsum(2.0 * np.pi * f / float(rate))
    return (float(amp) * np.sin(ph)).astype(np.float32)


def iq(bits, rate=None, dev_hz=DEV_HZ, amp=0.9, audio_rate=AUDIO_RATE):
    """On the air: the audio above, frequency-modulated the way the radio would send it."""
    import txlib
    a = audio(bits, rate=audio_rate)
    return txlib.fm_iq(a, audio_rate, rate=(rate or txlib.DEFAULT_RATE), dev_hz=float(dev_hz), amp=amp)


def for_unit(uid, op=0x01, arg=0x80, extra=None, preamble=0):
    """The ordinary case: say 'this is unit N'. The op and arg are whatever these radios are programmed
    for - 0x01/0x80 is the pairing the reference encoder's own examples use for a PTT ID - and they are
    passed straight through rather than looked up in a table this module has no authority to invent."""
    return frame_bits(op, arg, uid, extra=extra, preamble=preamble)


# ------------------------------------------------------------------------------------------------ receiving
def _mixed(samples, rate):
    """The two tones mixed down and running-summed, once for the whole recording.

    How much of one tone is in one bit period is that tone's DFT bin over that window, which is the sum of
    the mixed signal across it - so a running sum computed once answers it for EVERY bit period and every
    sub-bit timing by subtraction. Doing it per window instead, a sample at a time in Python, is what the
    first version of this did: three minutes of audio is four million samples, and it would still be going.
    """
    np = _np()
    x = np.asarray(samples, dtype=np.float64)
    t = np.arange(len(x))
    out = []
    for f in (TONE_0, TONE_1):
        z = x * np.exp(-2j * np.pi * float(f) * t / float(rate))
        out.append(np.concatenate([[0.0 + 0.0j], np.cumsum(z)]))
    return out


def soft_bits(mix, n_samples, rate, offset=0.0):
    """Bits and a confidence each, from the running sums, at one sub-bit timing."""
    np = _np()
    spb = float(rate) / BAUD
    n = int((n_samples - offset) / spb)
    if n < len(SYNC) + BLOCK:
        return np.zeros(0, dtype=np.uint8), np.zeros(0)
    i = np.arange(n)
    a = (offset + i * spb).astype(np.int64)
    b = np.minimum((offset + (i + 1) * spb).astype(np.int64), n_samples)
    e0 = np.abs(mix[0][b] - mix[0][a]) ** 2
    e1 = np.abs(mix[1][b] - mix[1][a]) ** 2
    tot = e0 + e1 + 1e-18
    return (e1 > e0).astype(np.uint8), np.abs(e1 - e0) / tot


def _sync_at(bits, tol=4):
    """Where the sync word is, and how many of its bits were wrong. -1 if it is not there.

    A match count by correlation rather than a Python loop over every position: on a long recording there
    are a quarter of a million positions to try and eight timings to try them at.
    """
    np = _np()
    want = np.array([1 if c == '1' else -1 for c in SYNC], dtype=np.float64)
    if len(bits) < len(want) + BLOCK:
        return (len(want) + 1, -1)
    sig = np.where(np.asarray(bits) > 0, 1.0, -1.0)
    corr = np.correlate(sig, want, mode='valid')
    corr = corr[:len(bits) - len(want) - BLOCK + 1]
    if not len(corr):
        return (len(want) + 1, -1)
    i = int(np.argmax(corr))
    d = int(round((len(want) - corr[i]) / 2.0))
    return (d, i) if d <= tol else (d, -1)


def demod(samples, rate, phases=8):
    """Find the burst: try sub-bit timings and both tone polarities, keep whichever reads the sync cleanest.

    The polarity is searched rather than assumed because a recording may have come through a discriminator
    either way up, and getting it wrong reads every bit backwards.
    """
    spb = float(rate) / BAUD
    mix = _mixed(samples, rate)
    n = len(samples)
    best = None
    for p in range(int(phases)):
        off = p * spb / float(phases)
        b, conf = soft_bits(mix, n, rate, off)
        if not len(b):
            continue
        for inv in (False, True):
            bb = (b ^ 1).astype(b.dtype) if inv else b
            d, at = _sync_at(bb)
            if at >= 0 and (best is None or d < best['sync_errors']):
                best = {'sync_errors': d, 'sync_at': at, 'bits': bb, 'conf': conf,
                        'inverted': inv, 'offset': off}
    return best


def _solve_from(positions, y):
    """Take bit positions in the order given, keep the ones that add something, and solve for the inputs.

    One pass does both jobs: a position whose column is already spanned tells us nothing new and is skipped,
    so feeding positions in order of the demodulator's confidence picks the most reliable 32 equations there
    are. Returns None if 32 independent ones never turn up.
    """
    piv = {}
    for p in positions:
        c, r = COLS[p], int(y[p])
        while c:
            b = c.bit_length() - 1
            if b in piv:
                pc, pr = piv[b]
                c ^= pc
                r ^= pr
            else:
                piv[b] = (c, r)
                break
        if len(piv) == 32:
            break
    if len(piv) < 32:
        return None
    x = 0
    for b in sorted(piv):                  # each pivot row's other bits are below it, so climb
        c, r = piv[b]
        v = r
        rest = c ^ (1 << b)
        while rest:
            i = rest.bit_length() - 1
            v ^= (x >> i) & 1
            rest ^= 1 << i
        if v:
            x |= 1 << b
    return x


def _encode_int(v, first):
    out = BASE_FIRST if first else BASE_SECOND
    for i in range(32):
        if (v >> i) & 1:
            out ^= ROWS[i]
    return out


def _bytes_of(v, order):
    four = [0, 0, 0, 0]
    for k in range(32):
        if (v >> k) & 1:
            four[order[k] // 8] |= 1 << (order[k] % 8)
    return tuple(four)


def read_block(bits, conf=None, first=True, tries=150):
    """Read one block: recover its four bytes, correcting what the code can correct.

    Picks its 32 equations from the bits the demodulator was most sure of, solves, re-encodes, and counts
    what is left over. Then tries other sets of equations and keeps the best answer. Bit 0 is the parity of
    the block before, and bit 1 is the block marker, so neither is scored as a data bit.
    """
    import random
    np = _np()
    b = np.asarray([int(c) for c in bits], dtype=np.uint8) if isinstance(bits, str) else np.asarray(bits)
    if len(b) != BLOCK:
        raise Refused('a block is %d bits, not %d' % (BLOCK, len(b)))
    base = BASE_FIRST if first else BASE_SECOND
    basebits = np.array([int(c) for c in format(base, '0%db' % BLOCK)], dtype=np.uint8)
    y = (b ^ basebits)                                   # what the code itself has to explain
    order = _ORDER_FIRST if first else _ORDER_SECOND
    score = list(FREE)
    conf = None if conf is None else np.asarray(conf)
    if conf is not None and len(conf) >= BLOCK:
        ranked = sorted(score, key=lambda p: -float(conf[p]))
    else:
        ranked = list(score)
    rnd = random.Random(0xC246)
    best = None
    suspect = set()
    # Three passes, cheapest first. The demodulator's own confidence usually settles it in one solve. If
    # bits are left over, the positions where the re-encoded frame disagrees ARE the likely errors, so the
    # next solve puts them last and takes its equations from elsewhere - which is what closes the gap
    # between "some errors" and the ten this code can actually carry. Random orders are the last resort.
    for attempt in range(int(tries) + 1):
        if attempt == 0:
            pool = ranked
        elif suspect and best is not None and best[0] <= 2 * CORRECTS and attempt % 3:
            # only worth refining when the answer so far is already plausible: a solve that is wildly out
            # disagrees with half the frame, and that is not a list of suspects, it is noise
            head = [p for p in ranked if p not in suspect]
            rnd.shuffle(head)
            pool = head + [p for p in ranked if p in suspect]
        else:
            pool = rnd.sample(score, len(score))
        x = _solve_from(pool, y)
        if x is None:
            continue
        got = _encode_int(x, first)
        gotbits = np.array([int(c) for c in format(got, '0%db' % BLOCK)], dtype=np.uint8)
        bad = np.flatnonzero(gotbits[2:] ^ b[2:]) + 2
        wrong = int(len(bad))
        if best is None or wrong < best[0]:
            best = (wrong, x, gotbits)
            suspect = set(int(p) for p in bad)
        if best[0] == 0:
            break
    if best is None:
        return None
    wrong, x, gotbits = best
    if wrong > CORRECTS:
        return None
    return {'bytes': _bytes_of(x, order), 'corrected': wrong,
            'bits': ''.join(map(str, gotbits.tolist()))}


def read_frames(samples, rate, limit=4):
    """Every MDC burst in a stretch of audio, as op / arg / unit and any extra bytes."""
    np = _np()
    out = []
    pos = 0
    data = np.asarray(samples, dtype=np.float64)
    spb = float(rate) / BAUD
    while len(out) < int(limit):
        r = demod(data[pos:], rate)
        if r is None:
            break
        at = r['sync_at'] + len(SYNC)
        bits, conf = r['bits'], r['conf']
        if at + BLOCK > len(bits):
            break
        one = read_block(bits[at:at + BLOCK], conf[at:at + BLOCK], first=True)
        if one is None:
            pos += int((r['sync_at'] + len(SYNC)) * spb) + 1
            continue
        op, arg, lo, hi = one['bytes']
        got = {'op': op, 'arg': arg, 'unit': (hi << 8) | lo, 'corrected': one['corrected'],
               'sync_errors': r['sync_errors'], 'inverted': r['inverted'], 'double': False, 'extra': None,
               # where the sync word began, in samples from the start of what we were given: a caller
               # walking a long recording window by window needs this to tell one burst from the same
               # burst seen again in the next window's overlap
               'at': int(pos + r['offset'] + r['sync_at'] * spb)}
        used = at + BLOCK
        if used + BLOCK <= len(bits):
            two = read_block(bits[used:used + BLOCK], conf[used:used + BLOCK], first=False)
            if two is not None:
                want = (sum(1 for c in one['bits'] if c == '1') + 1) % 2
                if int(bits[used]) == want:
                    got['double'] = True
                    got['extra'] = two['bytes']
                    got['corrected'] += two['corrected']
                    used += BLOCK
        out.append(got)
        pos += int(used * spb) + 1
        if pos >= len(data):
            break
    return out


def packets_in(path, out_dir=None, timeout=300):
    """Read a raw I/Q recording for MDC bursts, through the same demodulation the pager reader uses."""
    import tempfile
    import wave
    import signalling
    tmp = out_dir or tempfile.mkdtemp(prefix='mdc-')
    info = signalling.demod_recording(path, tmp, max_secs=MAX_SECS)
    wav = info['audio'] if isinstance(info, dict) and 'audio' in info else info
    if isinstance(wav, dict):
        wav = wav.get('path')
    np = _np()
    with wave.open(wav, 'rb') as w:
        rate = w.getframerate()
        raw = w.readframes(w.getnframes())
    a = np.frombuffer(raw, dtype='<i2').astype(np.float64) / 32768.0
    return {'rate': rate, 'frames': read_frames(a, rate), 'audio': wav}


# ------------------------------------------------------------------------------- what the screen asks for
def describe(f):
    """One line a person can read, with no claim about what the op byte means."""
    s = 'unit %04d' % f['unit'] if f['unit'] < 10000 else 'unit %d' % f['unit']
    s += '  op %02X arg %02X' % (f['op'], f['arg'])
    if f.get('double') and f.get('extra'):
        s += '  extra %s' % ' '.join('%02X' % b for b in f['extra'])
    if f.get('corrected'):
        s += '  (%d bit%s corrected)' % (f['corrected'], '' if f['corrected'] == 1 else 's')
    return s


def self_check(rate=AUDIO_RATE, errors=(0, 1, 3, 6, 10)):
    """The closed loop, on the kit, with no reference implementation needed: build a frame, modulate it,
    demodulate it, read it back, and do it again with bits deliberately broken."""
    np = _np()
    cases = []
    for uid, op, arg, extra in ((1234, 0x01, 0x80, None), (65535, 0x55, 0xAA, (1, 2, 3, 4)),
                                (1, 0x23, 0x00, None)):
        bits = frame_bits(op, arg, uid, extra=extra)
        a = audio(bits, rate=rate)
        got = read_frames(a, rate)
        ok = (len(got) == 1 and got[0]['unit'] == uid and got[0]['op'] == op and got[0]['arg'] == arg
              and (extra is None or tuple(got[0]['extra'] or ()) == extra))
        cases.append(('unit %d%s' % (uid, ' double' if extra else ''), ok, 0))
    bits = frame_bits(0x01, 0x80, 4321)
    for e in errors:
        broken = list(bits)
        start = PREAMBLE_BITS + len(SYNC)
        rnd = __import__('random').Random(e or 1)
        for p in rnd.sample(range(start, start + BLOCK), e):
            broken[p] = '1' if broken[p] == '0' else '0'
        a = audio(''.join(broken), rate=rate)
        got = read_frames(a, rate)
        ok = len(got) == 1 and got[0]['unit'] == 4321
        cases.append(('%d bits broken' % e, ok, e))
    return cases
