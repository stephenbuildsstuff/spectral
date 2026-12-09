#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""keeloq.py off the kit: the frame from Microchip's own field widths, the timing and button order measured
against rtl_433, and the thing it must keep refusing to claim - that it can open anything."""
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, '..', '..', 'share')))
import keeloq as K                                                       # noqa: E402
import txcheck                                                           # noqa: E402
ok = fail = skip = 0
msgs = []


def check(n, c, i=''):
    global ok, fail
    if c:
        ok += 1
    else:
        fail += 1
        msgs.append('%s%s' % (n, (': ' + str(i)) if i != '' else ''))
    print('  %-64s %s' % (n, 'ok' if c else 'FAILED'))


def skipped(n, why):
    global skip
    skip += 1
    print('  %-64s skipped (%s)' % (n, why))


# ------------------------------------------------------------------ the field widths, from the data sheet
print('the frame, as Microchip states it')
check('66 bits', K.BITS == 66)
check('32 encrypted, 28 serial, 4 button, two status bits',
      K.HOP_BITS + K.SERIAL_BITS + K.BUTTON_BITS_N + 2 == K.BITS)
check('a 28-bit serial is the limit', K.SERIAL_BITS == 28)
b = K.frame(0x1234567, 0x1, 0x89ABCDEF)
check('a frame is 66 characters of 0 and 1', len(b) == 66 and set(b) <= {'0', '1'})
check('the encrypted half goes first', b[:32] == ''.join('1' if (0x89ABCDEF >> i) & 1 else '0'
                                                         for i in range(32)))
check('then the serial, least significant bit first',
      b[32:60] == ''.join('1' if (0x1234567 >> i) & 1 else '0' for i in range(28)))

# ------------------------------------------------------------------- the measured timing and button order
print('\nthe parts that were measured rather than quoted')
check('the preamble is 12 TE, not the 23 an unverified summary claimed', K.PREAMBLE_TE == 12)
check('the header gap is 10 TE', K.HEADER_TE == 10)
check('the guard is 39 TE', K.GUARD_TE == 39)
check('TE is 400, 200 or 100 microseconds', K.TE_US == (400, 200, 100))
p = K.pulses(b)
check('the pulse train is preamble + header + 66 bits', len(p) == 12 + 66)
check('the preamble is 50%% duty', all(x == (400, 400) for x in p[:11]))
check('the header gap follows it', p[11] == (400, 10 * 400))
check('a 1 is the short pulse with the long gap', p[12 + b.index('1')] == (400, 800))
check('a 0 is the long pulse with the short gap', p[12 + b.index('0')] == (800, 400))
check('the guard closes the frame', p[-1][1] == 39 * 400)
check('the button nibble is the measured permutation', K.BUTTON_BITS == (8, 1, 2, 4))
check('...so on-air bit 0 means button 8', K.air_to_button('1000') == 8)
check('...and on-air bits 1, 2, 3 mean 1, 2, 4',
      (K.air_to_button('0100'), K.air_to_button('0010'), K.air_to_button('0001')) == (1, 2, 4))
check('the permutation is its own inverse both ways',
      all(K.air_to_button(''.join(str(x) for x in K.button_to_air(v))) == v for v in range(16)))
check('all four together is the learn indication', K.LEARN == 0xF)

# ------------------------------------------------------------------------------------- our own round trip
print('\nour own frame and reader agree')
rnd = random.Random(300)
bad = []
for _ in range(60):
    serial = rnd.randrange(1 << 28)
    button = rnd.randrange(16)
    hop = rnd.randrange(1 << 32)
    vlow, rpt = rnd.randrange(2), rnd.randrange(2)
    r = K.read(K.frame(serial, button, hop, vlow=vlow, rpt=rpt))
    if (r['serial'], r['button'], r['hop'], r['vlow'], r['rpt']) != (serial, button, hop, vlow, rpt):
        bad.append((serial, button, hop, r))
check('60 random frames read back exactly', not bad, bad[:1])
r = K.read(K.frame(0x1234567, 0xF, 1, vlow=1, rpt=1))
check('the learn indication is reported', r['learn'] == 1)
check('a low battery reads as battery_ok 0', r['battery_ok'] == 0 and r['vlow'] == 1)
check('a repeat is reported', r['rpt'] == 1)
check('the hopping code comes back as it went in, and nothing more is claimed',
      r['hop'] == 1 and r['hop_hex'] == '00000001')

# ---------------------------------------------------------------------------------------- what it refuses
print('\nwhat it refuses')
for name, call in (('a serial above 28 bits', lambda: K.frame(1 << 28, 0, 0)),
                   ('a negative serial', lambda: K.frame(-1, 0, 0)),
                   ('a hopping code above 32 bits', lambda: K.frame(0, 0, 1 << 32)),
                   ('a button above 15', lambda: K.frame(0, 16, 0)),
                   ('a TE these encoders do not use', lambda: K.pulses(b, 333)),
                   ('a frame of the wrong length', lambda: K.read('1010')),
                   ('a frame that is not bits', lambda: K.read('x' * 66))):
    try:
        call()
        check('refused %s' % name, False, 'it was allowed')
    except K.Refused:
        check('refused %s' % name, True)
    except Exception as exc:
        check('refused %s' % name, False, 'wrong error: %s' % type(exc).__name__)

# ------------------------------------------------------------------------------ against rtl_433, the claim
print('\nagainst rtl_433, which is the whole claim')
if not txcheck.have_rtl433():
    for n in ('rtl_433 reads every field back exactly', 'the flags come back the right way round'):
        skipped(n, 'rtl_433 is not on this machine')
else:
    rows = []
    for serial, button, hop, vlow, rpt in ((0x1234567, 0x1, 0x89ABCDEF, 0, 0),
                                           (0x0ABCDEF, 0x8, 0x12345678, 1, 0),
                                           (0x0000001, 0x4, 0x00000001, 0, 0),
                                           (0xFFFFFFF, 0x1, 0x89ABCDEF, 0, 0),
                                           (0x1234567, 0xF, 0x89ABCDEF, 0, 0)):
        r = K.check_keeloq(serial, button, hop, vlow=vlow, rpt=rpt)
        rows.append((serial, button, hop, vlow, rpt, r))
    check('rtl_433 reads every field back exactly',
          all(r.get('named_match') for *_, r in rows),
          [('%07X' % s, b_, '%08X' % h) for s, b_, h, _, _, r in rows if not r.get('named_match')])
    first = rows[0][5].get('named') or []
    check('...and names it %s' % K.MODEL, first and first[0].get('model') == K.MODEL,
          first[0].get('model') if first else None)
    low = (rows[1][5].get('named') or [{}])[0]
    check('a low battery reads as battery_ok 0 at the decoder', low.get('battery_ok') == 0, low)
    learn = (rows[4][5].get('named') or [{}])[0]
    check('all four buttons reads as learn at the decoder', learn.get('learn') == 1, learn)
    # the one corner it cannot do, stated rather than hidden
    r = K.check_keeloq(0xFFFFFFF, 0xF, 0xFFFFFFFF, rpt=1)
    check('a frame with almost no zero bits does NOT decode, and that is expected',
          not r.get('named_match'), r.get('named_match'))

# ------------------------------------------------------------------------------- what it must keep saying
print('\nwhat the module must keep refusing to claim')
src = open(os.path.join(HERE, '..', '..', 'share', 'keeloq.py'), encoding='utf-8').read()
check('it says in as many words that it cannot open anything', 'cannot open anything' in src)
check('it says the manufacturer key is not derivable',
      'is not derivable from any number of captures' in src)
check('it says a real receiver will reject a frame built here', 'will reject it' in src)
check('it does not pretend to compute a next hop',
      'next hop' not in src.lower() or 'cannot' in src.lower())
check('it names no manufacturer key anywhere',
      not any(x in src.upper() for x in ('MANUFACTURER_KEY', 'MFG_KEY', 'KEY = 0X')))
check('it credits the data sheet for the field widths', 'DS21137G' in src)
check('it says which parts were measured instead', 'was MEASURED' in src)

print('\n%d ok, %d failed, %d skipped' % (ok, fail, skip))
for m in msgs:
    print('  - %s' % m)
sys.exit(1 if fail else 0)
