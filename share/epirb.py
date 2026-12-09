# SPDX-License-Identifier: GPL-3.0-or-later
"""epirb: reading a 406 MHz distress beacon - EPIRB, ELT or PLB - out of a recording. RECEIVE ONLY.

WHAT THIS IS AND IS NOT. A 406 MHz beacon is a distress alert: a maritime EPIRB, an aviation ELT or a
personal PLB, heard by Cospas-Sarsat satellites and acted on by a rescue coordination centre. Reading one
tells you a beacon is transmitting, whose it is and where it says it is. That is all this does, and it is all
it is allowed to do:

  * RECEIVE ONLY. There is no transmit path in this module and there will not be one. Imitating a distress
    beacon is on the barred list and it is not a close call - the alert goes to a rescue service.
  * NOTHING IS SAVED. It reads a recording the operator already made and reports to the screen.
  * IT DOES NOT SYNTHESISE A BURST. The test does, in the cloud, to prove the decoder against the
    specification's own worked examples. That synthesiser is deliberately not here: a beacon synthesiser
    sitting on the kit is an EPIRB transmitter by the back door, whatever it is called.

WHERE THE NUMBERS COME FROM. The Cospas-Sarsat specification C/S T.001, "Specification for Cospas-Sarsat 406
MHz Distress Beacons", downloaded 1 Dec 2026. Two issues were read: Issue 4 Rev. 4 (February 2019) and the
current Issue 4 Rev. 14 (15 October 2026). Every figure below was compared between the two and is IDENTICAL -
the frame, the sync patterns, the modulation and both error-correcting codes have not changed - so nothing
here rests on a superseded document.

This mattered because the specification was the blocker. It gives the generator polynomials AND a worked
example for each, which is exactly what the rule in brands.py demands and exactly what could not be guessed.

  THE AIR (section 2.2, 2.3)
    406.0 - 406.1 MHz, 160 ms of unmodulated carrier, then the message at 400 bps +/-0.1%.
    Data encoded BIPHASE-L. The carrier is PHASE modulated +/-1.1 +/-0.1 radians peak.
    Short message 112 bits in all, long message 144.

  THE FRAME (sections 2.2.4.1 to 2.2.4.4, Annex A1.1)
    The 112 and the 144 are the WHOLE transmission, the 24 sync bits included - which is worth saying because
    getting that wrong puts every field 24 bits out. Every bit number below, and every index in this module,
    is the specification's own numbering, counted from 1 at the first bit-sync bit.

    bits 1-15     bit synchronisation: fifteen "1"s
    bits 16-24    frame synchronisation: 000101111 normally, 011010000 in SELF-TEST
                  (the self-test pattern is the last 8 bits complemented, which is how a test beacon is told
                  from a real alert - and the difference between a curiosity and a call to a rescue centre)
    bit 25        format flag: 0 short, 1 long
    bits 25-85    first protected data field, PDF-1
    bits 86-106   BCH-1
    bits 107-112  non-protected data (short) or the start of PDF-2 (long)
    bits 107-132  second protected data field, PDF-2 (long only)
    bits 133-144  BCH-2 (long only)

  THE ERROR CORRECTION (Annex B), with the specification's own worked examples, which this module's test
  reproduces exactly:
    BCH-1  a shortened (127,106) triple-error-correcting code, used as (82,61) over bits 25-106.
           g(X) = m1(X).m3(X).m5(X) = X21+X18+X17+X15+X14+X12+X11+X8+X7+X6+X5+X+1 = 1001101101100111100011
           Worked example: the sample beacon with 15 Hex ID ADCD0 08004 40401 gives BCH-1
           001011001010101001001.
    BCH-2  a double-error-correcting (38,26) code over bits 107-144.
           g(x) = (1+x+x6)(1+x+x2+x4+x6) = 1+x3+x4+x5+x8+x10+x12 = 1010100111001
           Worked example: PDF-2 10010101110000000000010111 gives BCH-2 000101010001.

  THE IDENTITY. Bits 26-85 are the "15 Hex ID" - the sixty bits a rescue coordination centre identifies the
  beacon by, and the thing worth reading off the screen and nothing else. Bits 27-36 are the country of
  registration as an ITU Maritime Identification Digit.

  THE POSITION. Two layouts are decoded here, both taken from the specification's own figures:
    Standard/National location protocols (Figure A8): a coarse position in PDF-1 - 1 bit N/S and 9 bits of
      latitude degrees in quarter-degree steps, 1 bit E/W and 10 bits of longitude degrees - and an offset in
      PDF-2 of minutes and 4-second steps, with its own sign, to a resolution of 4 seconds.
    User-location protocols (Figure A7): the position itself in PDF-2 - 1 bit N/S, 7 bits of latitude
      degrees, 4 bits of minutes in 4-minute steps; 1 bit E/W, 8 bits of longitude degrees, 4 bits of
      minutes. The specification's BCH-2 worked example IS a position in this layout (43 32' N, 001 28' E),
      so the layout and the arithmetic are checked by the same example that checks the code.

WHAT IS NOT DECODED, said plainly rather than left to be discovered: the identification data inside PDF-1
differs by protocol (MMSI, aircraft address, operator designator, serial number) and only the protocol CODE
is reported, not the field broken out. The 15 Hex ID carries all of it and is what gets looked up.
"""
import os
import re
import tempfile

BITS_SHORT, BITS_LONG = 112, 144
SYNC_BITS = '111111111111111'           # fifteen ones
FRAME_NORMAL = '000101111'
FRAME_TEST = '011010000'                # the last eight complemented: a self-test, not an alert
BAUD = 400.0
CHIPS = 2                               # biphase-L: two chips a bit
CARRIER_MS = 160.0
BAND_MHZ = (406.0, 406.1)
BCH1_G = 0b1001101101100111100011       # 22 bits
BCH2_G = 0b1010100111001                # 13 bits
BCH1_BITS, BCH2_BITS = 21, 12
PDF1 = (25, 85)                         # inclusive, 1-based, as the specification numbers them
BCH1 = (86, 106)
PDF2 = (107, 132)
BCH2 = (133, 144)
MAX_SECS = 180.0
CHUNK = 1 << 20
# Protocol codes. Location protocols use four bits (37-40), user protocols three (37-39).
LOC_PROTOCOL = {0b0010: 'EPIRB, MMSI', 0b0011: 'ELT, 24-bit aircraft address',
                0b0101: 'ELT, operator designator and serial', 0b0110: 'EPIRB, serial',
                0b0111: 'PLB, serial', 0b0100: 'ELT, serial', 0b1000: 'ship security',
                0b1100: 'EPIRB, MMSI (fixed)', 0b1110: 'TEST', 0b1010: 'RLS', 0b1011: 'ELT(DT)'}
USER_PROTOCOL = {0b010: 'maritime (MMSI or radio call sign)', 0b110: 'radio call sign',
                 0b001: 'aircraft nationality and registration', 0b011: 'serial (ELT, PLB, EPIRB)',
                 0b111: 'TEST'}


class Refused(Exception):
    """The recording or the request is not something this can read. Nothing is written."""


def _np():
    try:
        import numpy as np
    except ImportError:
        raise Refused('numpy is not on this kit, so a recording cannot be read')
    return np


# ---------------------------------------------------------------------------------------------------------
# the error-correcting codes
# ---------------------------------------------------------------------------------------------------------
def bch(bits, gen, nparity):
    """The check field for a run of data bits: the remainder of (data << nparity) / gen, modulo 2."""
    s = ''.join(c for c in str(bits) if c in '01')
    if not s:
        raise Refused('there are no bits to protect')
    glen = gen.bit_length()
    v = int(s, 2) << nparity
    for i in range(len(s) + nparity - 1, nparity - 1, -1):
        if v & (1 << i):
            v ^= gen << (i - glen + 1)
    return format(v & ((1 << nparity) - 1), '0%db' % nparity)


def syndrome(field, gen, nparity):
    """Zero when the whole protected field (data followed by its check bits) is consistent."""
    s = ''.join(c for c in str(field) if c in '01')
    glen = gen.bit_length()
    v = int(s, 2)
    for i in range(len(s) - 1, glen - 2, -1):
        if v & (1 << i):
            v ^= gen << (i - glen + 1)
    return v & ((1 << nparity) - 1)


def correct(field, gen, nparity, max_errors=2):
    """Find and fix up to `max_errors` wrong bits in a protected field.

    By syndrome table rather than by a full algebraic decoder: the syndrome of a single wrong bit at each
    position is precomputed, so one error is a lookup and two are a pairwise match. That is the honest
    extent of it - BCH-1 can correct three in principle and this stops at two, which the result says.

    Returns (fixed bits, [positions], True) or (the field unchanged, [], False).
    """
    s = ''.join(c for c in str(field) if c in '01')
    n = len(s)
    if syndrome(s, gen, nparity) == 0:
        return s, [], True
    single = {}
    for i in range(n):
        flipped = s[:i] + ('1' if s[i] == '0' else '0') + s[i + 1:]
        single[syndrome(flipped, gen, nparity) ^ syndrome(s, gen, nparity)] = i
    want = syndrome(s, gen, nparity)
    if want in single:
        i = single[want]
        return s[:i] + ('1' if s[i] == '0' else '0') + s[i + 1:], [i], True
    if max_errors >= 2:
        keys = list(single)
        for a in keys:
            b = want ^ a
            if b in single and single[b] != single[a]:
                i, j = sorted((single[a], single[b]))
                out = list(s)
                for k in (i, j):
                    out[k] = '1' if out[k] == '0' else '0'
                out = ''.join(out)
                if syndrome(out, gen, nparity) == 0:
                    return out, [i, j], True
    return s, [], False


# ---------------------------------------------------------------------------------------------------------
# the message
# ---------------------------------------------------------------------------------------------------------
def _slice(bits, a, b):
    """Bits a..b inclusive, numbered from 1 the way the specification numbers them."""
    return bits[a - 1:b]


def hex_id(bits):
    """The 15 Hex ID: bits 26-85, which is what a rescue coordination centre looks the beacon up by."""
    v = _slice(bits, 26, 85)
    if len(v) != 60:
        return ''
    return '%015X' % int(v, 2)


def position_standard(bits):
    """Coarse position from PDF-1 and the offset from PDF-2, for the location protocols (Figure A8)."""
    lat_ns, lat_deg = _slice(bits, 65, 65), _slice(bits, 66, 74)
    lon_ew, lon_deg = _slice(bits, 75, 75), _slice(bits, 76, 85)
    if len(lon_deg) != 10:
        return None
    lat = int(lat_deg, 2) * 0.25
    lon = int(lon_deg, 2) * 0.25
    fine = None
    if len(bits) >= BITS_LONG:
        dlat_sign, dlat_min, dlat_sec = _slice(bits, 113, 113), _slice(bits, 114, 118), _slice(bits, 119, 122)
        dlon_sign, dlon_min, dlon_sec = _slice(bits, 123, 123), _slice(bits, 124, 128), _slice(bits, 129, 132)
        if len(dlon_sec) == 4:
            dla = (int(dlat_min, 2) + int(dlat_sec, 2) * 4 / 60.0) / 60.0
            dlo = (int(dlon_min, 2) + int(dlon_sec, 2) * 4 / 60.0) / 60.0
            # the offset sign: 0 is minus, 1 is plus, and it is applied to the MAGNITUDE, so a westerly
            # longitude plus an offset goes further west (the specification spells this out with examples)
            lat += dla if dlat_sign == '1' else -dla
            lon += dlo if dlon_sign == '1' else -dlo
            fine = True
    return {'lat': round(lat * (-1 if lat_ns == '1' else 1), 5),
            'lon': round(lon * (-1 if lon_ew == '1' else 1), 5),
            'resolution': '4 seconds' if fine else '15 minutes (no offset in this message)',
            'from': 'standard location protocol'}


def position_user(bits):
    """The position itself, out of PDF-2, for the user-location protocols (Figure A7).

    This is the layout the specification's own BCH-2 worked example uses, so it is checked by that example.
    """
    if len(bits) < BITS_LONG:
        return None
    ns, deg, minutes = _slice(bits, 108, 108), _slice(bits, 109, 115), _slice(bits, 116, 119)
    ew, dego, mino = _slice(bits, 120, 120), _slice(bits, 121, 128), _slice(bits, 129, 132)
    if len(mino) != 4:
        return None
    lat = int(deg, 2) + int(minutes, 2) * 4 / 60.0
    lon = int(dego, 2) + int(mino, 2) * 4 / 60.0
    return {'lat': round(lat * (-1 if ns == '1' else 1), 5),
            'lon': round(lon * (-1 if ew == '1' else 1), 5),
            'resolution': '4 minutes', 'from': 'user-location protocol',
            'source': 'internal' if _slice(bits, 107, 107) == '1' else 'external'}


def decode(bits, self_test=False):
    """A whole transmission as its parts.

    `bits` is the complete 112 or 144 bits INCLUDING the 24 sync bits, so every index here is the
    specification's own bit number. Passing only the part after the sync puts every field 24 bits out, which
    is the first thing that went wrong building this.
    """
    s = ''.join(c for c in str(bits) if c in '01')
    if len(s) not in (BITS_SHORT, BITS_LONG):
        raise Refused('a beacon transmission is %d or %d bits in all, the 24 sync bits included; this is %d'
                      % (BITS_SHORT, BITS_LONG, len(s)))
    long_msg = _slice(s, 25, 25) == '1'
    out = {'bits': len(s), 'self_test': bool(self_test), 'format': 'long' if long_msg else 'short',
           'format_flag': _slice(s, 25, 25), 'protocol_flag': _slice(s, 26, 26),
           'country': int(_slice(s, 27, 36), 2), 'hex_id': hex_id(s)}
    if _slice(s, 26, 26) == '0':
        code = int(_slice(s, 37, 40), 2)
        out['protocol'] = LOC_PROTOCOL.get(code, 'location protocol, code %s' % _slice(s, 37, 40))
        out['protocol_bits'] = _slice(s, 37, 40)
        out['kind'] = 'location'
    else:
        code = int(_slice(s, 37, 39), 2)
        out['protocol'] = USER_PROTOCOL.get(code, 'user protocol, code %s' % _slice(s, 37, 39))
        out['protocol_bits'] = _slice(s, 37, 39)
        out['kind'] = 'user'
    # the first protected field
    field1 = _slice(s, PDF1[0], BCH1[1])
    fixed1, where1, ok1 = correct(field1, BCH1_G, BCH1_BITS)
    out['bch1'] = {'ok': ok1, 'corrected': where1, 'was': _slice(s, BCH1[0], BCH1[1]),
                   'recomputed': bch(_slice(s, PDF1[0], PDF1[1]), BCH1_G, BCH1_BITS)}
    if where1:
        s = s[:PDF1[0] - 1] + fixed1 + s[BCH1[1]:]
        out['hex_id'] = hex_id(s)
    if long_msg:
        field2 = _slice(s, PDF2[0], BCH2[1])
        fixed2, where2, ok2 = correct(field2, BCH2_G, BCH2_BITS)
        out['bch2'] = {'ok': ok2, 'corrected': where2, 'was': _slice(s, BCH2[0], BCH2[1]),
                       'recomputed': bch(_slice(s, PDF2[0], PDF2[1]), BCH2_G, BCH2_BITS)}
        if where2:
            s = s[:PDF2[0] - 1] + fixed2
        out['position'] = position_user(s) if out['kind'] == 'user' else position_standard(s)
        if out['kind'] == 'location':
            out['homing_121'] = _slice(s, 112, 112) == '1'
    else:
        out['position'] = None
    out['message'] = s
    return out


def words(m):
    """One line for the screen - what an operator needs to read off it and nothing more."""
    if not m:
        return 'nothing read'
    parts = []
    parts.append('SELF-TEST beacon' if m.get('self_test') else 'A 406 MHz DISTRESS BEACON')
    parts.append('%s message' % m.get('format'))
    parts.append('country %s' % m.get('country'))
    parts.append(m.get('protocol') or '?')
    parts.append('15 Hex ID %s' % m.get('hex_id'))
    p = m.get('position')
    if p:
        parts.append('%.4f, %.4f (to %s)' % (p['lat'], p['lon'], p['resolution']))
    b1 = (m.get('bch1') or {})
    b2 = (m.get('bch2') or {})
    if b1.get('ok') and (not m.get('bits') == BITS_LONG or b2.get('ok', True)):
        fixed = len(b1.get('corrected') or []) + len(b2.get('corrected') or [])
        parts.append('error correction clean' if not fixed else '%d bit%s corrected' % (fixed, '' if fixed == 1 else 's'))
    else:
        parts.append('ERROR CORRECTION FAILED - treat the reading as unreliable')
    return ' · '.join(parts)


# ---------------------------------------------------------------------------------------------------------
# reading it off the air, out of a recording
# ---------------------------------------------------------------------------------------------------------
def mhz_of(path):
    """The centre frequency out of the file name, as the receiver writes it."""
    m = re.search(r'baseband_(\d+)Hz', os.path.basename(str(path or '')), re.I)
    return (int(m.group(1)) / 1e6) if m else None


def phase_of(iq, rate):
    """The carrier taken out, leaving the phase modulation: this is what biphase-L rides on.

    The samples are TRIMMED TO THE BURST first, and that is not tidiness. Phase is meaningless where there
    is no signal: ten milliseconds of noise on either end unwraps into whatever it likes, and the straight
    line fitted to take the carrier drift out then tilts the whole burst with it. Trimmed, the same burst
    reads perfectly; untrimmed, it would not decode at all - which is exactly what happened the first time
    a burst was read out of a whole recording rather than on its own.

    After trimming, the carrier is the strongest bin of the burst's own spectrum, removed; what is left
    swings between about +1.1 and -1.1 radians.
    """
    np = _np()
    a = np.asarray(iq)
    if len(a) < int(rate * 0.05):
        raise Refused('that is too short to hold a beacon burst')
    mag = np.abs(a)
    strong = mag > 0.5 * float(np.median(np.sort(mag)[-max(1, len(mag) // 10):]))
    where = np.where(strong)[0]
    if len(where) > int(rate * 0.05):
        # exactly to the strong region and no further in: trimming a couple of milliseconds off the inside
        # as well looked tidier and cost the last bit of the message (111 of 112 came back clean).
        a = a[where[0]:where[-1] + 1]
        if len(a) < int(rate * 0.05):
            raise Refused('the burst is too short once its quiet ends are trimmed')
    n = 1 << int(np.floor(np.log2(min(len(a), 1 << 20))))      # the largest power of two that FITS
    sp = np.fft.fftshift(np.abs(np.fft.fft(a[:n] * np.hanning(n))))
    k = int(np.argmax(sp)) - n // 2
    off = k * float(rate) / n
    t = np.arange(len(a)) / float(rate)
    base = a * np.exp(-2j * np.pi * off * t)
    ph = np.unwrap(np.angle(base))
    # take out any residual slope, so the two phase states sit either side of zero
    if len(ph) > 2:
        sl = np.polyfit(np.arange(len(ph)), ph, 1)
        ph = ph - np.polyval(sl, np.arange(len(ph)))
    return ph.astype(np.float32), off


def bits_from_phase(ph, rate, baud=BAUD):
    """Biphase-L bits out of the phase signal, by trying every bit-clock offset and both senses.

    No phase-locked loop: a burst is under four hundred milliseconds, the sync is twenty-four known bits, and
    a plain search over the clock offset finds it or there is nothing there. The two modulation senses are
    both tried for the same reason a real receiver must - the absolute phase of a received carrier is not
    knowable, so the sync pattern is what settles which way round it is.
    """
    np = _np()
    chip = float(rate) / (baud * CHIPS)
    nchips = int(len(ph) / chip)
    if nchips < 2 * (24 + BITS_SHORT):
        raise Refused('that is too short to hold a beacon message')
    best = None
    for frac in np.arange(0.0, 1.0, 0.1):
        idx = ((np.arange(nchips) + frac) * chip).astype(int)
        idx = idx[idx < len(ph)]
        lev = ph[idx]
        for sense in (1, -1):
            c = (lev * sense > 0).astype(np.int8)
            # biphase-L: a bit is two chips, and they must differ. 10 is one value, 01 the other.
            pairs = c[:len(c) // 2 * 2].reshape(-1, 2)
            good = pairs[:, 0] != pairs[:, 1]
            bits = ''.join('1' if (a and not b) else '0' if (b and not a) else 'x'
                           for a, b in pairs)
            for start in (0, 1):
                s = bits[start:] if start else bits
                hit = _find_sync(s)
                if hit is None:
                    continue
                at, test = hit
                score = float(np.mean(good))
                if best is None or score > best['score']:
                    best = {'bits': s, 'at': at, 'self_test': test, 'score': score,
                           'sense': sense, 'frac': float(frac), 'clean_chips': score}
    if best is None:
        raise Refused('no beacon frame in it: the bit and frame synchronisation patterns are not there')
    return best


def _find_sync(bits):
    """Where the 15 ones and the frame pattern are, and whether it is the self-test pattern."""
    for pat, test in ((FRAME_NORMAL, False), (FRAME_TEST, True)):
        want = SYNC_BITS + pat
        i = bits.find(want)
        if i >= 0:
            return i + len(want), test
        # a beacon that has been running repeats; allow a few of the fifteen ones to be missing at the start
        for drop in (1, 2, 3, 4, 5):
            j = bits.find(SYNC_BITS[drop:] + pat)
            if j >= 0:
                return j + len(SYNC_BITS) - drop + len(pat), test
    return None


def read_burst(iq, rate):
    """One burst of samples to a decoded message."""
    ph, off = phase_of(iq, rate)
    found = bits_from_phase(ph, rate)
    start = found['at'] - 24                       # back to bit 1: the frame includes its own sync
    if start < 0:
        raise Refused('the burst starts part way through its synchronisation')
    after = found['bits'][found['at']:]
    want = BITS_LONG if after[:1] == '1' else BITS_SHORT
    frame = found['bits'][start:start + want]
    if len(frame) < want or 'x' in frame:
        raise Refused('the message is incomplete or the bit clock slipped (%d of %d bits clean)'
                      % (sum(1 for c in frame if c in '01'), want))
    m = decode(frame, self_test=found['self_test'])
    m['carrier_offset_hz'] = round(off, 1)
    m['modulation_sense'] = found['sense']
    return m


def beacons_in(path, max_secs=MAX_SECS):
    """Every beacon burst in a recording. Nothing is saved and nothing is transmitted."""
    import wave
    np = _np()
    p = str(path or '')
    if not os.path.isfile(p):
        raise Refused('there is no such recording')
    try:
        w = wave.open(p, 'rb')
    except (wave.Error, EOFError, OSError) as exc:
        raise Refused('that is not a WAV recording this can read (%s)' % str(exc)[:60])
    with w:
        ch, sw, rate, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        if ch != 2 or sw != 2:
            raise Refused('this needs a raw I/Q recording (2 channels, 16-bit); that one is %d channel%s, '
                          '%d-bit' % (ch, '' if ch == 1 else 's', sw * 8))
        secs = n / float(rate or 1)
        if secs > max_secs:
            raise Refused('that recording is %.0f s; this reads up to %.0f s' % (secs, max_secs))
        raw = w.readframes(n)
    a = np.frombuffer(raw, dtype='<i2').astype(np.float32)
    iq = (a[0::2] + 1j * a[1::2]) / 32768.0
    mag = np.abs(iq)
    # a burst is half a second of carrier in an otherwise quiet band: find the loud stretches
    win = max(1, int(rate * 0.01))
    env = np.convolve(mag, np.ones(win) / win, mode='same')
    thr = float(np.median(env) + 4 * (np.median(np.abs(env - np.median(env))) + 1e-9))
    loud = env > max(thr, float(np.max(env)) * 0.25)
    out, errs = [], []
    i = 0
    while i < len(loud):
        if not loud[i]:
            i += 1
            continue
        j = i
        while j < len(loud) and loud[j]:
            j += 1
        if (j - i) / float(rate) >= 0.30:                  # a message alone is 280-360 ms
            try:
                m = read_burst(iq[max(0, i - win):min(len(iq), j + win)], rate)
                m['at'] = round(i / float(rate), 2)
                out.append(m)
            except Refused as exc:
                errs.append({'at': round(i / float(rate), 2), 'secs': round((j - i) / float(rate), 2),
                             'why': str(exc)[:90]})
        i = j
    return {'file': {'name': os.path.basename(p), 'secs': round(secs, 2), 'sample_rate': int(rate),
                     'mhz': mhz_of(p)},
            'beacons': out, 'skipped': errs[:6], 'summary': rx_words(secs, out, errs, mhz_of(p))}


def rx_words(secs, found, errs, mhz):
    parts = ['%.1f s%s' % (secs, (' at %g MHz' % mhz) if mhz else '')]
    if mhz is not None and not (BAND_MHZ[0] - 0.05 <= mhz <= BAND_MHZ[1] + 0.05):
        parts.append('NOT in the 406.0-406.1 MHz beacon band, so nothing was expected')
    if found:
        parts.append('%d beacon burst%s' % (len(found), '' if len(found) == 1 else 's'))
        tests = sum(1 for m in found if m.get('self_test'))
        if tests:
            parts.append('%d of them self-test' % tests)
    else:
        parts.append('no beacon burst in it')
    if errs:
        parts.append('%d loud stretch%s that would not decode' % (len(errs), '' if len(errs) == 1 else 'es'))
    return ' · '.join(parts)
