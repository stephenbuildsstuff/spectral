# SPDX-License-Identifier: GPL-3.0-or-later
"""keeloq: reading and building Microchip KeeLoq (HCS200/HCS300) remote frames.

WHAT THIS IS FOR. KeeLoq is the hopping-code encoder inside a very large share of car fobs, gate remotes and
garage openers. The Remotes screen has always been able to say "that is KeeLoq and it is rolling", and the
Index said that was the honest limit. It was not the limit: most of a KeeLoq frame is NOT encrypted, and the
readable half is exactly what a researcher wants off a capture - which remote it was, which button, and
whether the battery is going.

WHAT THIS DOES NOT DO, said first because it is the thing that matters. **It cannot open anything.** A KeeLoq
receiver checks the 32-bit hopping half against its own counter using a 64-bit manufacturer key it shares
with the fob. That key is not in the frame, is not derivable from any number of captures, and no amount of
reverse engineering produces it - so a frame built here carries whatever hopping value you hand it, and a
real receiver will reject it. What this is good for is reading a capture, and building frames with chosen
fields to see how a receiver behaves. If you want to operate a client's own gate, capture their remote and
replay it, or use Security+ where the counter maths is known.

THE FRAME, and which parts came from where. Microchip's HCS300 data sheet (DS21137G, sections 4.1-4.2 and
Figures 4-1/4-2) is a public document and gives the field widths:

  * 66 bits, transmitted LEAST SIGNIFICANT BIT FIRST;
  * 32 bits of encrypted hopping code;
  * then a 34-bit fixed portion: a 28-bit serial number (32 are allocated, "only the lower order 28 bits
    are transmitted"), 4 button bits, and two status bits - VLOW and RPT.

What the data sheet's text did NOT give us - the PWM split, the preamble and header counts, the guard, and
the order of the four button bits, where its own figure is ambiguous between two readings - was MEASURED
against rtl_433's own KeeLoq decoder, used as a black box. Forty-eight frame shapes were built and offered
to it; eight decoded, and the one that returns every field exactly as it was set is:

  * **preamble 12 TE** at 50 % duty - NOT the 23 that a summary of the data sheet's timing table claimed,
    which is why it is measured here and not quoted;
  * **header gap 10 TE** (4 also works);
  * **logic 1 = 1 TE high then 2 TE low; logic 0 = 2 TE high then 1 TE low**;
  * **the encrypted half first**, then the fixed half;
  * **guard 39 TE**, and TE itself is 400 us, or 200 or 100 by the data sheet's BSL bits.

THE BUTTON BITS, measured one at a time because the figure would not settle it. Setting bit 0 of the on-air
nibble makes rtl_433 report button 8; bits 1, 2 and 3 make it report 1, 2 and 4. So the nibble is permuted,
and BUTTON_BITS below is that permutation rather than a guess. With all four set the decoder also reports
learn=1, which is the HCS200/300 learn indication.

HOW IT IS CHECKED. rtl_433's decoder reads back the serial and the hopping value exactly across their whole
range - 0000001/00000001, FFFFFFF/FFFFFFFF and 0ABCDEF/12345678 all round-trip - with the battery and repeat
flags the right way round (VLOW set reads as battery_ok 0). It names the device Microchip-HCS200. That is an
implementation we did not write agreeing with every field we set, which is what the rule in brands.py asks
for.
"""
import os


class Refused(Exception):
    """Something this module will not do, with the reason in the message."""


def _np():
    try:
        import numpy as np
    except ImportError:
        raise Refused('numpy is not on this kit, so samples cannot be built')
    return np


# --------------------------------------------------------------------------------------------- the frame
BITS = 66
HOP_BITS = 32
SERIAL_BITS = 28
BUTTON_BITS_N = 4
PREAMBLE_TE = 12                   # measured, not the 23 an unverified summary claimed
HEADER_TE = 10
GUARD_TE = 39
TE_US = (400, 200, 100)            # the data sheet's BSL settings; 400 is the default
MODEL = 'Microchip-HCS200'         # what rtl_433 calls it
MHZ = (300.0, 315.0, 390.0, 418.0, 433.92)   # where these remotes are found
# The on-air button nibble is permuted against the value a decoder reports. Measured one bit at a time:
# on-air bit 0 -> 8, bit 1 -> 1, bit 2 -> 2, bit 3 -> 4.
BUTTON_BITS = (8, 1, 2, 4)
LEARN = 0xF                        # all four together is the learn indication


def check_serial(serial):
    n = int(serial)
    if not 0 <= n < (1 << SERIAL_BITS):
        raise Refused('a KeeLoq serial is 28 bits, 0 to %d, not %r' % ((1 << SERIAL_BITS) - 1, serial))
    return n


def check_hop(hop):
    n = int(hop)
    if not 0 <= n < (1 << HOP_BITS):
        raise Refused('the hopping code is 32 bits, 0 to %d, not %r' % ((1 << HOP_BITS) - 1, hop))
    return n


def check_button(button):
    n = int(button)
    if not 0 <= n <= 0xF:
        raise Refused('the button is four bits, 0 to 15, not %r' % (button,))
    return n


def check_te(te):
    n = int(te)
    if n not in TE_US:
        raise Refused('TE is %s microseconds on these encoders, not %r'
                      % (' or '.join(str(x) for x in TE_US), te))
    return n


def button_to_air(button):
    """The reported button value to the four on-air bits, using the measured permutation."""
    button = check_button(button)
    return [1 if button & BUTTON_BITS[i] else 0 for i in range(BUTTON_BITS_N)]


def air_to_button(bits):
    """The four on-air bits back to the value a decoder reports."""
    out = 0
    for i, b in enumerate(bits[:BUTTON_BITS_N]):
        if int(b):
            out |= BUTTON_BITS[i]
    return out


def _lsb(value, n):
    return ''.join('1' if (value >> i) & 1 else '0' for i in range(n))


def frame(serial, button, hop, vlow=0, rpt=0):
    """The 66 bits, in the order they go on the air: the encrypted half, then serial, button and the flags."""
    serial = check_serial(serial)
    hop = check_hop(hop)
    air = button_to_air(button)
    bits = (_lsb(hop, HOP_BITS) + _lsb(serial, SERIAL_BITS) + ''.join(str(b) for b in air)
            + ('1' if vlow else '0') + ('1' if rpt else '0'))
    if len(bits) != BITS:
        raise Refused('that came out as %d bits, not %d' % (len(bits), BITS))
    return bits


def read(bits):
    """A captured 66-bit frame back into its fields.

    The hopping half is handed back as it was received and nothing more is claimed about it: without the
    manufacturer key it is 32 bits of ciphertext, and the counter inside it cannot be read.
    """
    bits = str(bits or '').strip()
    if len(bits) != BITS or set(bits) - {'0', '1'}:
        raise Refused('a KeeLoq frame is %d bits of 0 and 1, not %d characters' % (BITS, len(bits)))
    val = lambda s: sum((1 << i) for i, c in enumerate(s) if c == '1')
    hop = val(bits[:HOP_BITS])
    serial = val(bits[HOP_BITS:HOP_BITS + SERIAL_BITS])
    air = bits[HOP_BITS + SERIAL_BITS:HOP_BITS + SERIAL_BITS + BUTTON_BITS_N]
    button = air_to_button(air)
    return {'serial': serial, 'serial_hex': '%07X' % serial, 'button': button,
            'buttons': [i for i in range(4) if button & (1 << i)],
            'learn': 1 if button == LEARN else 0,
            'hop': hop, 'hop_hex': '%08X' % hop,
            'vlow': int(bits[-2]), 'battery_ok': 0 if int(bits[-2]) else 1, 'rpt': int(bits[-1]),
            'bits': bits}


def pulses(bits, te=TE_US[0]):
    """[(pulse_us, gap_us), ...] for one frame: the 50 % duty preamble, the header gap, the bits, the guard."""
    te = check_te(te)
    bits = str(bits or '')
    if len(bits) != BITS or set(bits) - {'0', '1'}:
        raise Refused('a KeeLoq frame is %d bits of 0 and 1' % BITS)
    out = [(te, te)] * (PREAMBLE_TE - 1)
    out.append((te, HEADER_TE * te))
    for b in bits:
        # measured: a 1 is the SHORT pulse with the long gap, a 0 the long pulse with the short gap
        out.append((te, 2 * te) if b == '1' else (2 * te, te))
    out[-1] = (out[-1][0], GUARD_TE * te)
    return out


def flex(te=TE_US[0]):
    """The timing spec the rest of the stack passes around, so a KeeLoq frame goes through the same path
    as every other remote."""
    te = check_te(te)
    return {'m': 'OOK_PWM', 's': te, 'l': 2 * te, 'r': (GUARD_TE + 6) * te, 'g': GUARD_TE * te}


def iq(bits, te=TE_US[0], repeats=3, rate=None, amp=0.9):
    """On the air, through the same OOK path the named remotes use."""
    import txlib
    return txlib.ook_iq(pulses(bits, te), flex(te), repeats=repeats,
                        rate=(rate or txlib.DEFAULT_RATE), amp=amp)


def for_press(serial, button, hop, te=TE_US[0], vlow=0, rpt=0):
    """One press, as bits and as the timing that carries them."""
    bits = frame(serial, button, hop, vlow=vlow, rpt=rpt)
    return {'bits': bits, 'flex': flex(te), 'te': int(te), 'read': read(bits),
            'detail': 'KeeLoq serial %07X button %X hop %08X' % (check_serial(serial),
                                                                 check_button(button), check_hop(hop))}


def check_keeloq(serial, button, hop, te=TE_US[0], mhz=433.92, rate=None, vlow=0, rpt=0):
    """Build a press and ask rtl_433 what it reads, which is the whole claim this module makes."""
    import txcheck
    import txlib
    rate = int(rate or 250000)
    samples = iq(frame(serial, button, hop, vlow=vlow, rpt=rpt), te=te, repeats=3, rate=rate)
    return txcheck.check(samples, mhz, rate=rate, expect={'model': MODEL, 'id': '%07X' % check_serial(serial),
                                                          'encrypted': '%08X' % check_hop(hop),
                                                          'button': check_button(button)})


def words(r):
    """One line for the screen from a reading."""
    s = 'remote %s, button %X' % (r['serial_hex'], r['button'])
    if r.get('learn'):
        s += ' (all four - the learn indication)'
    s += ', hopping code %s' % r['hop_hex']
    if not r.get('battery_ok'):
        s += ', BATTERY LOW'
    if r.get('rpt'):
        s += ', a repeat of the one before'
    return s
