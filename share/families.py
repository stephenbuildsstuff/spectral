# SPDX-License-Identifier: GPL-3.0-or-later
"""families: build a fixed-code frame from its ENCODER FAMILY - by its named fields, not by typing microseconds.

What was already here. `txlib.replay_capture` rebuilds a capture from its own sliced bits and its own measured
timings and puts it back on the air, refusing a rolling code outright. So "send this capture again" is done,
and this module does not repeat it.

What was missing, and what a door or gate job actually needs:

  * **change a named field and send that.** A gate remote captured once gives 24 bits; the useful question is
    what the SAME remote's other buttons do - the bollard, the second gate, the pedestrian door. An EV1527
    frame is a 20-bit factory ID and 4 button bits, and an HT12E frame is 8 address bits and 4 data bits, so
    the button can be changed without touching the identity. That is a field edit on a capture, keeping the
    capture's own measured timings.
  * **build one from values you already know**, with no capture at hand - from a previous report, from another
    tool, or to exercise a receiver on the bench.

WHERE THE TIMINGS COME FROM, which is the whole honesty of this module. The encoder datasheets state the frame
structure in words but draw the per-bit carrier-on/carrier-off split in a FIGURE: the PT2262 datasheet says
"one bit waveform consists of 2 pulse cycles. Each pulse cycle has 16 oscillating time periods", and the sync
is "4 bits long with 1/8 bit width pulse", but the ratio itself is in a picture. The Holtek 212-series sheet is
the same. So this module does NOT ship a datasheet number it could not read:

  * editing a capture uses THE CAPTURE'S OWN measured short, long and gap widths. Nothing is guessed, and the
    result is the same waveform the remote itself sent, with different bits in it.
  * building from typed values needs a unit, and if the family has no published one the operator gives it. The
    screen says which of the two it is using, every time.

WHAT CHANGED ON 3 DECEMBER 2026, AND WHY. Until then this module built EV1527 and PT2262 frames as a FIXED
pulse with the bit in the GAP after it, at a 275 us unit taken from a write-up. That was wrong, and it was found
by asking rtl_433's own NAMED decoders - written by other people from real remotes - to read our frames: not
one of them claimed a single frame. Every x1527-style decoder rtl_433 ships says the opposite in its own notes
(generic_remote.c "Generic remotes and sensors using PT2260/PT2262 SC2260/SC2262 EV1527 protocol", the Akhan
HS1527 decoder, Chuango "x1527 style", and the EV1527 universal-remote conf): these chips key the PULSE WIDTH,
"short pulse is 0, long pulse is 1", a short pulse being a quarter of the bit and a long one three quarters,
and each 24-bit word is closed by a short sync pulse and a long silence ("Last bit ... is always 1"). The
receive side of this kit (subghz.FAMILIES) already said OOK_PWM; only this table was wrong. No frame of the
wrong shape ever left the kit - there has never been a transmit-capable radio on it.

So, for EV1527 and PT2262 (`x1527` below):

  * a 1 is a long pulse (3 units on, 1 off) and a 0 a short one (1 on, 3 off); a word is 24 such bits, then a
    short pulse and 31 units of silence. rtl_433's analyser reads a short pulse as 1, so it slices our frame as
    the INVERSE of the chip's bits with that closing pulse as a 25th bit - exactly as it slices a real remote,
    which is why a real capture is 25 bits;
  * a capture's bits are turned back into the chip's own (capture_logical), so "the button" of a captured
    remote is the chip's button and not its inverse;
  * NO unit is claimed for either. It is set per remote by a resistor: rtl_433's own decoders are written for
    316, 369, 464 and 568 us. A typed frame takes the unit you give; a capture brings its own;
  * the check that proves it is the strong one: rtl_433's Akhan (HS1527, 20-bit ID + 4-bit button) and
    Generic-Remote (16 + 8, tri-state) decoders read our frames back with the IDs and buttons we put in.

HT12E and the CAME-style 12-bit family have NOT had that check: nothing on this kit that knows those remotes
has read our frames back, and a CAME frame built from rtl_433's own CAME conf description was not read by that
conf's decoder either. They are built as before, marked unverified, and ookbrute refuses to sweep them - a
sweep in a wrong shape would open nothing and read in a report as "not vulnerable".

Nothing here transmits. It builds pulses for txlib, which applies the band guard, the time cap, the burst limit
and the audit log, and which has no transmit-capable radio to use until the LimeSDR Micro is fitted. A gate or a
door belongs to somebody: this is for a client's own equipment, with their say-so.
"""
import re

HEX_RE = re.compile(r'^[0-9a-fA-F]+$')
BITS_RE = re.compile(r'^[01]+$')
DEFAULT_REPEATS = 4                      # our choice, as a hand-held remote sends; stated as ours on screen

UNIT_SOURCE = ('No unit is claimed for any family. An x1527 remote\'s unit is set by a resistor and varies per '
               'remote (rtl_433\'s own decoders are written for 316, 369, 464 and 568 us); the other families\' '
               'datasheets draw their timing in a figure. A capture carries its own; a typed frame takes yours.')

# Where the x1527 shape is published, and how ours was checked. Quoted on screen.
X1527_SOURCE = ('rtl_433\'s own x1527 decoders (generic_remote.c, akhan_100F14.c, chuango.c) and its EV1527 '
                'universal-remote conf: pulse width keyed, "short pulse is 0, long pulse is 1", 24 bits then a '
                'short sync pulse and a long silence. Checked by those decoders reading our frames back.')

# key -> the frame's shape. `unit_us` None means "no published unit: it must come from a capture or be given".
# `mod` is how the bits are keyed: OOK_PPM is a fixed mark with the gap carrying the bit, OOK_PWM is a short or
# long mark. `sync` is (mark, gap) in units of the short width sent BEFORE the bits, or None. `sync_after` is the
# x1527 closing pulse: (mark, silence) AFTER the bits. `verified` is how an independent decoder read our frames
# back, or None when nothing has - ookbrute sweeps only verified shapes.
SHAPES = {
    'ev1527': {
        'name': 'EV1527 / RT1527 / HS1527',
        'bits': 24, 'mod': 'OOK_PWM', 'ratio': 3, 'unit_us': None, 'sync': None, 'sync_after': (1, 31),
        'fields': [('id', 0, 20, 'the factory chip ID - never changes'),
                   ('button', 20, 24, 'which button')],
        'what': 'The commonest chip in gate remotes, doorbells, PIR sensors and call buttons. A 20-bit factory '
                'ID and 4 button bits, keyed by pulse width.',
        'source': X1527_SOURCE + ' The 20 + 4 field split is the chip\'s own; rtl_433\'s HS1527 decoder reads '
                  'it the same way.',
        'verified': 'rtl_433\'s Akhan HS1527 decoder reads our frames back with the ID and button we built',
    },
    'pt2262': {
        'name': 'PT2262 / SC2262 / HX2262',
        'bits': 24, 'mod': 'OOK_PWM', 'ratio': 3, 'unit_us': None, 'sync': None, 'sync_after': (1, 31),
        'fields': [],
        # Twelve tri-state PINS, each sent as two of the 24 bits: 0 = 00, 1 = 11, open (F) = 01. The split is
        # the common one - eight address pins and four data pins, as a PT2272-L4 decodes it and as rtl_433's
        # Generic-Remote reads it (a 16-bit house code and an 8-bit command). ookbrute sweeps a set of pins.
        'pins': [('address', 0, 8, 'the eight address pins - DIP switches or solder links'),
                 ('data', 8, 12, 'the four data pins - which button')],
        'what': 'Twelve tri-state bits sent as two pulses each, so it slices to 24 bits. The address is set by '
                'DIP switches or solder links, so it is fixed and often shared across a whole site.',
        'source': X1527_SOURCE + ' Princeton\'s PT2262 datasheet V3.9 for the structure (12 tri-state bits '
                  'then a sync).',
        'verified': 'rtl_433\'s Generic-Remote (SC226x) decoder reads our frames back with the house code '
                    'and command we built',
    },
    'ht12e': {
        'name': 'HT12E / HT12A (Holtek 212)',
        'bits': 12, 'mod': 'OOK_PWM', 'ratio': 2, 'unit_us': None, 'sync': (1, 23),
        'fields': [('address', 0, 8, 'the DIP-switch address'),
                   ('data', 8, 12, 'the four data bits')],
        'what': 'Eight address bits and four data bits, the address set by DIP switches. A small address space, '
                'which is the finding in itself.',
        'source': 'Holtek HT12A/HT12E datasheet Rev 1.20 for the 8+4 split and the A0-to-AD11 order. Its bit '
                  'waveform is a figure, so no unit is claimed - and the waveform built here has not been read '
                  'back by any decoder that knows these remotes.',
        'verified': None,
    },
    'came12': {
        'name': 'CAME / NICE FLO style (12-bit)',
        'bits': 12, 'mod': 'OOK_PPM', 'ratio': 3, 'unit_us': None, 'sync': (1, 31),
        'fields': [],
        'what': 'A 12-bit fixed code used by several European gate and barrier brands. Twelve bits is a very '
                'small code space.',
        'source': 'Our own captures (job 374 onwards) for the shape. No datasheet, so no unit is claimed, and '
                  'the waveform has not been read back by a decoder that knows these remotes.',
        'verified': None,
    },
    'wide24': {
        'name': 'a 24-bit fixed-code encoder',
        'bits': 24, 'mod': 'OOK_PPM', 'ratio': 3, 'unit_us': None, 'sync': None,
        'fields': [],
        'what': 'A 24-bit frame that slices consistently but does not match a family cleanly. Almost always a '
                'fixed-code encoder of some kind.',
        'source': 'Our own captures. No datasheet, so no unit is claimed.',
        'verified': None,
    },
}


class Unknown(Exception):
    """No such family, field or value. Nothing is built."""


def families():
    """What a frame can be built for, for the screen."""
    out = []
    for key, s in sorted(SHAPES.items()):
        out.append({'key': key, 'name': s['name'], 'bits': s['bits'], 'mod': s['mod'],
                    'unit_us': s['unit_us'], 'what': s['what'], 'source': s['source'],
                    'verified': s.get('verified'),
                    'fields': [{'key': k, 'lo': lo, 'hi': hi, 'what': w, 'bits': hi - lo}
                               for k, lo, hi, w in s['fields']]})
    return out


def shape(key):
    s = SHAPES.get(str(key or '').lower())
    if not s:
        raise Unknown('this kit has no shape for %r' % str(key)[:24])
    return s


def fields_of(key, bits):
    """The named fields read out of a bit string: {'id': {'bits': '...', 'value': n}, ...}."""
    s = shape(key)
    b = str(bits or '')
    if not BITS_RE.match(b):
        raise Unknown('that is not a string of 0s and 1s')
    out = {}
    for name, lo, hi, _ in s['fields']:
        if hi <= len(b):
            part = b[lo:hi]
            out[name] = {'bits': part, 'value': int(part, 2), 'lo': lo, 'hi': hi}
    return out


def set_field(key, bits, name, value):
    """A bit string with one named field replaced. The rest of the frame, the identity included, is untouched."""
    s = shape(key)
    b = str(bits or '')
    if not BITS_RE.match(b):
        raise Unknown('that is not a string of 0s and 1s')
    for fname, lo, hi, _ in s['fields']:
        if fname != name:
            continue
        if hi > len(b):
            raise Unknown('this frame is %d bits, too short to hold %s' % (len(b), name))
        width = hi - lo
        try:
            v = int(value)
        except (TypeError, ValueError):
            raise Unknown('%s must be a whole number' % name)
        if not 0 <= v < (1 << width):
            raise Unknown('%s is %d bits, so 0 to %d' % (name, width, (1 << width) - 1))
        return b[:lo] + format(v, '0%db' % width) + b[hi:]
    raise Unknown('%s has no field called %r' % (s['name'], str(name)[:20]))


def _bits_from(key, bits=None, code=None, fields=None):
    """The frame's bits, from a bit string, a hex code, or named field values."""
    s = shape(key)
    n = s['bits']
    if bits:
        b = str(bits)
        if not BITS_RE.match(b):
            raise Unknown('the bits must be 0s and 1s')
        if len(b) != n:
            raise Unknown('%s is %d bits; that is %d' % (s['name'], n, len(b)))
        return b
    if code is not None and str(code) != '':
        c = str(code).strip().lower().replace('0x', '')
        if not HEX_RE.match(c):
            raise Unknown('the code must be hex digits')
        v = int(c, 16)
        if v >= (1 << n):
            raise Unknown('%s holds %d bits, so at most %x' % (s['name'], n, (1 << n) - 1))
        return format(v, '0%db' % n)
    if fields:
        if not s['fields']:
            raise Unknown('%s has no named fields; give it a code instead' % s['name'])
        b = '0' * n
        for name, lo, hi, _ in s['fields']:
            if name not in fields:
                raise Unknown('%s needs a value for %s' % (s['name'], name))
            b = set_field(key, b, name, fields[name])
        return b
    raise Unknown('give the frame as bits, as a hex code, or as its named fields')


def x1527(key):
    """True for the families keyed like an EV1527: pulse width, a long pulse a 1, a closing sync pulse."""
    return bool(shape(key).get('sync_after'))


def flip(bits):
    return ''.join('1' if c == '0' else '0' for c in str(bits))


PIN_BITS = {'0': '00', '1': '11', 'F': '01'}         # a PT2262 pin as its two bits (rtl_433: 01 is "Z", open)


def pin_bits(pins):
    """'01F1' -> '00110111': tri-state pins as the bits that carry them."""
    try:
        return ''.join(PIN_BITS[c] for c in str(pins).upper())
    except KeyError:
        raise Unknown('a pin is 0, 1 or F (open)')


def pins_of(bits):
    """The inverse; a pair that is no pin (10) reads as X."""
    back = {v: k for k, v in PIN_BITS.items()}
    b = str(bits)
    return ''.join(back.get(b[i:i + 2], 'X') for i in range(0, len(b) - 1, 2))


def capture_logical(cap, key):
    """The capture's bits as THIS family's chip sees them - or Unknown, saying why it cannot be this family.

    For an x1527 family rtl_433 slices the inverse of the chip's bits (it reads a short pulse as 1), with the
    closing sync pulse as a 25th bit, so a real remote's capture is 25 bits; the last word of a burst has no
    closing pulse after it and slices as 24. Both are turned back into the chip's 24. A capture that is not
    pulse-width keyed at about 1:3 is not an x1527 remote, whatever its length. Other families are taken as
    sliced: their mapping has not been established (see the module notes).
    """
    s = shape(key)
    bits = capture_bits(cap)
    if not bits:
        raise Unknown('this capture has no sliced bits, so there is no frame to build from')
    if not x1527(key):
        if len(bits) != s['bits']:
            raise Unknown('the capture is %d bits but %s is %d' % (len(bits), s['name'], s['bits']))
        return bits
    flex = (cap.get('flex') or {}) if isinstance(cap, dict) else {}
    if str(flex.get('m') or '').upper() != 'OOK_PWM':
        raise Unknown('%s keys the pulse WIDTH; this capture was read as %s, so it is not one'
                      % (s['name'], str(flex.get('m') or 'something else')))
    try:
        ratio = float(flex.get('l')) / float(flex.get('s'))
    except (TypeError, ValueError, ZeroDivisionError):
        raise Unknown('this capture has no short/long timing to check against %s' % s['name'])
    if not 2.2 <= ratio <= 3.8:
        raise Unknown('%s\'s long pulse is three times its short one; this capture\'s is %.1f times'
                      % (s['name'], ratio))
    if len(bits) == s['bits'] + 1 and bits[-1] == '1':
        bits = bits[:-1]                     # the closing sync pulse, read as a short pulse
    if len(bits) != s['bits']:
        raise Unknown('the capture is %d bits; %s is %d, or %d with its closing pulse'
                      % (len(capture_bits(cap)), s['name'], s['bits'], s['bits'] + 1))
    return flip(bits)


def slices_as(key, bits, flex):
    """What rtl_433's analyser reports for a frame we build: the check compares against THIS, not the chip's bits."""
    if x1527(key):
        return flip(bits) + '1'
    return flip(bits) if (flex or {}).get('invert') else str(bits)


def _flex(key, unit_us, from_capture=None):
    """The timing spec txlib keys the bits with: the capture's own if there is one, else the unit given."""
    s = shape(key)
    if isinstance(from_capture, dict) and from_capture.get('s'):
        f = dict(from_capture)
        f.setdefault('m', s['mod'])
        if x1527(key):
            # the chip's 1 is a LONG pulse and txlib keys a 1 as a short one, so the bits go out inverted. The
            # gap after the closing pulse is the capture's own measured one (txlib.inter_frame_us).
            f['m'], f['invert'] = 'OOK_PWM', True
        return f, 'the capture\'s own measured timing'
    if unit_us is None:
        unit_us = s['unit_us']
        where = 'the published unit for %s' % s['name']
    else:
        where = 'the unit you gave'
    if unit_us is None:
        raise Unknown('%s has no published timing on this kit, so give the short pulse width in microseconds '
                      '(or build it from a capture, which carries its own)' % s['name'])
    try:
        u = int(unit_us)
    except (TypeError, ValueError):
        raise Unknown('the unit must be a whole number of microseconds')
    if not 50 <= u <= 5000:
        raise Unknown('a short pulse of %d us is outside anything a remote sends (50 to 5000)' % u)
    if x1527(key):
        mark, quiet = s['sync_after']
        # g is the silence after the closing pulse, written in: txlib honours a gap longer than a data gap
        return {'m': 'OOK_PWM', 's': u, 'l': u * s['ratio'], 'g': u * quiet, 'r': u * (s['ratio'] + 1) + 4,
                'invert': True}, where
    return {'m': s['mod'], 's': u, 'l': u * s['ratio'], 'g': 0, 'r': u * (s['ratio'] + 1) + 4}, where


def frame_pulses(key, bits, flex):
    """One frame's pulses for txlib.

    A frame TYPED from values gets the family's sync in front, because nothing else says how its frames are
    separated. A frame built on a CAPTURE whose spec carries the measured gap between frames gets nothing
    added: it goes back out the way it was heard - the bits, the closing pulse, that gap - and the family's
    typed sync on top of the capture's own would be a second one that the remote never sent.
    """
    import txlib
    s = shape(key)
    pulses = txlib.bits_to_pulses(bits, flex)
    if s.get('sync_after'):
        # x1527: the word, then the short closing pulse; the silence after it is txlib's gap between frames.
        # So every word is followed by a sync and every word after the first is preceded by one - the stream a
        # held-down remote sends.
        mark, _ = s['sync_after']
        return pulses + [(int(flex['s']) * mark, 0)]
    if s['sync'] and txlib.measured_frame_gap(flex) is None:
        mark, gap = s['sync']
        pulses = [(flex['s'] * mark, flex['s'] * gap)] + pulses
    return pulses


def build(key, bits=None, code=None, fields=None, unit_us=None, capture_flex=None, repeats=None, mhz=None):
    """One frame, ready for txlib.ook_iq - the same shape brands.build returns, so the send path is shared."""
    s = shape(key)
    b = _bits_from(key, bits=bits, code=code, fields=fields)
    flex, where = _flex(key, unit_us, capture_flex)
    pulses = frame_pulses(key, b, flex)
    named = fields_of(key, b)
    detail = '%s %s' % (s['name'], ' '.join('%s %d' % (k, v['value']) for k, v in sorted(named.items()))
                        or ('code %x' % int(b, 2)))
    return {'family': key, 'name': s['name'], 'bits': b, 'pulses': pulses, 'flex': flex,
            'slices_as': slices_as(key, b, flex), 'verified': s.get('verified'),
            'fields': named, 'timing': where, 'mhz': mhz, 'detail': detail,
            'repeats': DEFAULT_REPEATS if repeats is None else int(repeats),
            'source': s['source'],
            'note': 'The timing comes from %s. Nothing here claims a datasheet figure it could not read: see '
                    'families.py.' % where}


def capture_family(cap):
    """The key of the family a capture was read as, or ''.

    A capture from the Remotes screen carries the family's NAME in 'family' and its key in 'family_key'
    (subghz.py). This used to read 'family' as a dict with a 'key' in it - the shape the unit test's made-up
    capture had - and so it raised on EVERY real capture: "change a field on this capture" has not worked on
    the kit since job 398, and nothing caught it because no test went through a capture shaped like a real
    one. Found 3 December 2026 wiring OOK Brute to the same captures. Both shapes are read now, and the test
    builds its capture the way the Remotes screen does: through rtl_433 and subghz.
    """
    if not isinstance(cap, dict):
        return ''
    fam = cap.get('family')
    if isinstance(fam, dict):
        return str(fam.get('key') or '')
    return str(cap.get('family_key') or '')


def capture_bits(cap):
    rows = (cap.get('rows') or []) if isinstance(cap, dict) else []
    return (max(rows, key=lambda r: r.get('bits') or 0).get('binary') if rows else '') or ''


def could_be(cap):
    """Every family this capture can be read as, the one the reader picked first.

    The reader has to pick one name for a frame several families share: EV1527 and PT2262 are the same
    waveform, and only EV1527 has a button field. This is the list to choose from instead of taking the
    reader's first pick as the only answer. A family is on it only if capture_logical accepts the capture.
    """
    was = capture_family(cap)
    keys = []
    for k in sorted(SHAPES):
        try:
            capture_logical(cap, k)
        except Unknown:
            continue
        keys.append(k)
    return ([was] if was in keys else []) + [k for k in keys if k != was]


def from_capture(cap, field=None, value=None, repeats=None, family=None):
    """A frame built from a capture, optionally with one named field changed.

    The capture supplies the family, the bits and the timing; only the named field moves. A rolling capture is
    refused for the same reason txlib refuses to replay one: its receiver has already moved past it.
    `family` reads the capture as another family of the same length (see could_be) instead of the one the
    reader picked.
    """
    if not isinstance(cap, dict):
        raise Unknown('that is not a capture')
    if (cap.get('proved') or cap.get('repeats')) == 'rolling':
        raise Unknown('this capture is a rolling code: changing a field and sending it would do nothing, '
                      'because its receiver has already moved past this code')
    key = capture_family(cap)
    if family not in (None, ''):
        if family not in could_be(cap):
            raise Unknown('this capture cannot be read as %r: it is not that family\'s length' % str(family)[:20])
        key = family
    if key not in SHAPES:
        raise Unknown('this capture was not read as a family this kit can build (%s)' % (key or 'none'))
    bits = capture_logical(cap, key)
    if field is not None:
        bits = set_field(key, bits, field, value)
    r = build(key, bits=bits, capture_flex=cap.get('flex'), repeats=repeats, mhz=cap.get('mhz'))
    r['from_capture'] = True
    r['changed'] = None if field is None else {'field': field, 'value': int(value)}
    if field is not None:
        r['detail'] += ' (%s changed to %d)' % (field, int(value))
    return r
