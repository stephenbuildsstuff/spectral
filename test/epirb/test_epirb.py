# SPDX-License-Identifier: GPL-3.0-or-later
"""406 MHz distress beacons, against the specification's own worked examples.

The anchor is Annex B of C/S T.001: it gives both generator polynomials AND a worked example for each, so the
error correction is checked against a published answer rather than against our own reading of it. Everything
above that - the frame, the sync patterns, the position layouts - is then checked by building a burst and
reading it back.

THE SYNTHESISER LIVES HERE, NOT IN THE MODULE, and that is deliberate: a 406 MHz beacon synthesiser sitting
on the kit is an EPIRB transmitter by the back door. This one makes samples in memory, in the cloud, to prove
the decoder. Nothing it makes ever reaches the kit.
"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import os, sys, tempfile, wave
sys.path.insert(0, (REPO + '/share'))
import numpy as np
import epirb as ep
ok = True


def check(n, c, i=''):
    global ok
    ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))


def refused(fn):
    try:
        fn()
        return ''
    except ep.Refused as exc:
        return str(exc)


# ---------------------------------------------------------------- Annex B, the published worked examples
B1_BITS = ('0101 0110 1110 0110 1000 0000 0100'
           '0000 0000 0010 0010 0000 0010 0000'
           '0000 1001 0110 0101 0101 0010 0101'
           '0000').replace(' ', '')                       # the sample short message, bits 25-112
B1_PDF1 = B1_BITS[:61]
B1_WANT = '001011001010101001001'
B2_PDF2 = '10010101110000000000010111'
B2_WANT = '000101010001'

check('the 21-bit code reproduces the specification\'s worked example',
      ep.bch(B1_PDF1, ep.BCH1_G, 21) == B1_WANT, ep.bch(B1_PDF1, ep.BCH1_G, 21))
check('...and it is the same as bits 86-106 of that sample message', B1_BITS[61:82] == B1_WANT)
check('the 12-bit code reproduces its worked example too',
      ep.bch(B2_PDF2, ep.BCH2_G, 12) == B2_WANT, ep.bch(B2_PDF2, ep.BCH2_G, 12))
check('the 21-bit generator is the product of the three minimal polynomials the spec names',
      ep.BCH1_G == 0b1001101101100111100011)
check('the 12-bit generator is the product of its two factors', ep.BCH2_G == 0b1010100111001)
check('a protected field with its own check bits has a zero syndrome',
      ep.syndrome(B1_PDF1 + B1_WANT, ep.BCH1_G, 21) == 0)
check('...and one with a wrong bit does not',
      ep.syndrome(B1_PDF1[:-1] + ('1' if B1_PDF1[-1] == '0' else '0') + B1_WANT, ep.BCH1_G, 21) != 0)

# ---------------------------------------------------------------- error correction
field = B1_PDF1 + B1_WANT
for pos in (0, 7, 40, 60, 81):
    bad = field[:pos] + ('1' if field[pos] == '0' else '0') + field[pos + 1:]
    fixed, where, good = ep.correct(bad, ep.BCH1_G, 21)
    check('one wrong bit at %d is found and put back' % pos, good and where == [pos] and fixed == field,
          (good, where))
bad = list(field)
for pos in (3, 55):
    bad[pos] = '1' if bad[pos] == '0' else '0'
fixed, where, good = ep.correct(''.join(bad), ep.BCH1_G, 21)
check('two wrong bits are found and put back', good and where == [3, 55] and fixed == field, (good, where))
bad = list(field)
for pos in (2, 30, 70):
    bad[pos] = '1' if bad[pos] == '0' else '0'
fixed, where, good = ep.correct(''.join(bad), ep.BCH1_G, 21)
check('three wrong bits are NOT claimed to be fixed, which is the honest limit here', not good, where)

# ---------------------------------------------------------------- the message, from the sample beacon
# B1_BITS is bits 25-112 of the sample: 88 bits. The whole transmission is those plus the 24 sync bits.
SYNC24 = ep.SYNC_BITS + ep.FRAME_NORMAL
msg = SYNC24 + B1_BITS
check('the sample transmission is 112 bits in all, the sync included', len(msg) == 112, len(msg))
m = ep.decode(msg)
check('the sample message reads as a short one', m['format'] == 'short', m['format'])
check('...with the 15 Hex ID the specification prints for it', m['hex_id'] == 'ADCD00800440401',
      m['hex_id'])
check('...country 366, which is the USA', m['country'] == 366, m['country'])
check('...as a user protocol', m['kind'] == 'user' and 'serial' in m['protocol'], m['protocol'])
check('...and its error correction is clean', m['bch1']['ok'] and not m['bch1']['corrected'])
check('...which the line for the screen says', 'error correction clean' in ep.words(m), ep.words(m))

# ---------------------------------------------------------------- the position layouts
# the BCH-2 worked example IS a user-location position: 43 32' N, 001 28' E
pos_bits = '0' * 106 + B2_PDF2 + B2_WANT                      # bits 1-144, position in bits 107-144
pos_bits = pos_bits[:24] + '1' + pos_bits[25:]                # bit 25: a long message
p = ep.position_user(pos_bits)
check('the user-location position in the spec\'s own example reads back as 43 32\' N',
      abs(p['lat'] - (43 + 32 / 60.0)) < 1e-4, p['lat'])
check('...and 001 28\' E', abs(p['lon'] - (1 + 28 / 60.0)) < 1e-4, p['lon'])
check('...to a resolution of four minutes', p['resolution'] == '4 minutes')
check('...from an internal navigation device, as that example says', p['source'] == 'internal', p.get('source'))

# a standard-location position, built from the figure's own fields
std = ['0'] * 144
std[24] = '1'                                                  # long
std[25] = '0'                                                  # location protocol
def put(bits, a, b, value, width):
    s = format(int(value), '0%db' % width)
    bits[a - 1:b] = list(s)
put(std, 65, 65, 0, 1)                                         # north
put(std, 66, 74, int(29.5 / 0.25), 9)                          # 29.5 N
put(std, 75, 75, 1, 1)                                         # west
put(std, 76, 85, int(95.25 / 0.25), 10)                        # 95.25 W
put(std, 113, 113, 1, 1)                                       # +
put(std, 114, 118, 7, 5)                                       # 7 minutes
put(std, 119, 122, 3, 4)                                       # 3 x 4 seconds
put(std, 123, 123, 0, 1)                                       # -
put(std, 124, 128, 2, 5)
put(std, 129, 132, 0, 4)
q = ep.position_standard(''.join(std))
check('a standard-location coarse position plus its offset reads back',
      abs(q['lat'] - (29.5 + (7 + 12 / 60.0) / 60.0)) < 1e-4
      and abs(q['lon'] - -(95.25 - 2 / 60.0)) < 1e-4, (q['lat'], q['lon']))
check('...and says it is good to four seconds', q['resolution'] == '4 seconds', q['resolution'])

# ---------------------------------------------------------------- off the air: build a burst and read it
def burst(whole_frame, rate=48000, self_test=False, carrier_ms=ep.CARRIER_MS, snr_db=None, offset_hz=0.0):
    """A beacon burst as I/Q, the way the specification describes one. TEST ONLY - see the docstring.

    `whole_frame` is the complete 112 or 144 bits, sync included; the self-test flag swaps the frame
    synchronisation pattern in place rather than adding another one.
    """
    frame = whole_frame
    if self_test:
        frame = frame[:15] + ep.FRAME_TEST + frame[24:]
    chips = []
    for b in frame:
        chips += [1, 0] if b == '1' else [0, 1]               # biphase-L
    spc = rate / (ep.BAUD * ep.CHIPS)
    lead = int(carrier_ms / 1000.0 * rate)
    n = lead + int(len(chips) * spc)
    ph = np.zeros(n)
    for i, c in enumerate(chips):
        a, z = lead + int(i * spc), lead + int((i + 1) * spc)
        ph[a:z] = 1.1 if c else -1.1
    t = np.arange(n) / float(rate)
    iq = np.exp(1j * (ph + 2 * np.pi * offset_hz * t)).astype(np.complex64)
    if snr_db is not None:
        p = 10 ** (-snr_db / 20.0)
        iq = iq + (np.random.normal(0, p, n) + 1j * np.random.normal(0, p, n)).astype(np.complex64)
    return iq

m2 = ep.read_burst(burst(msg), 48000)
check('a short burst built to the spec is read back: the 15 Hex ID', m2['hex_id'] == 'ADCD00800440401',
      m2['hex_id'])
check('...the country', m2['country'] == 366, m2['country'])
check('...and it is not flagged self-test', m2['self_test'] is False)
m3 = ep.read_burst(burst(msg, self_test=True), 48000)
check('the self-test frame pattern is recognised as a self-test, not an alert', m3['self_test'] is True)
check('...and the line says so in the first words', ep.words(m3).startswith('SELF-TEST'), ep.words(m3)[:40])

long_msg = msg[:24] + '1' + msg[25:106] + B2_PDF2 + B2_WANT   # the same beacon, long, with a position
long_msg = long_msg[:144]
m4 = ep.read_burst(burst(long_msg), 48000)
check('a long burst reads back with a position', m4['format'] == 'long' and m4['position'],
      (m4['format'], m4.get('position')))
check('...which is the one in the spec\'s example',
      abs(m4['position']['lat'] - (43 + 32 / 60.0)) < 1e-4, m4['position'])

for rate in (24000, 96000, 250000):
    mm = ep.read_burst(burst(msg, rate=rate), rate)
    check('read back at %6d samples a second' % rate, mm['hex_id'] == 'ADCD00800440401', mm['hex_id'])
mm = ep.read_burst(burst(msg, offset_hz=900.0), 48000)
check('a carrier 900 Hz off centre is still read', mm['hex_id'] == 'ADCD00800440401',
      (mm['hex_id'], mm.get('carrier_offset_hz')))
mm = ep.read_burst(burst(msg, snr_db=20), 48000)
check('...and so is one with noise on it', mm['hex_id'] == 'ADCD00800440401', mm['hex_id'])

# ---------------------------------------------------------------- a whole recording
def recording(parts, rate=48000, name='baseband_406025000Hz_test.wav'):
    d = tempfile.mkdtemp(prefix='epirb-')
    p = os.path.join(d, name)
    whole = np.concatenate(parts)
    with wave.open(p, 'wb') as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(rate)
        i = np.empty(len(whole) * 2, dtype='<i2')
        i[0::2] = np.clip(whole.real, -1, 1) * 30000
        i[1::2] = np.clip(whole.imag, -1, 1) * 30000
        w.writeframes(i.tobytes())
    return p

quiet = (np.random.normal(0, 0.002, 48000 // 2)
         + 1j * np.random.normal(0, 0.002, 48000 // 2)).astype(np.complex64)
r = ep.beacons_in(recording([quiet, burst(msg), quiet, burst(long_msg, self_test=True), quiet]))
check('both bursts are found in a recording', len(r['beacons']) == 2, r['summary'])
check('...the first is an alert and the second a self-test',
      r['beacons'][0]['self_test'] is False and r['beacons'][1]['self_test'] is True,
      [b['self_test'] for b in r['beacons']])
check('...both give the same beacon identity', all(b['hex_id'] == 'ADCD00800440401' for b in r['beacons']),
      [b['hex_id'] for b in r['beacons']])
check('...and the file is described, with its frequency off the name',
      r['file']['mhz'] == 406.025 and r['file']['sample_rate'] == 48000, r['file'])
r2 = ep.beacons_in(recording([quiet, quiet]))
check('a recording with nothing in it says so', not r2['beacons'] and 'no beacon burst' in r2['summary'],
      r2['summary'])
r3 = ep.beacons_in(recording([quiet, burst(msg), quiet], name='baseband_433920000Hz_t.wav'))
check('a recording made outside the beacon band is read but the summary says it was the wrong band',
      'NOT in the 406' in r3['summary'], r3['summary'])

# ---------------------------------------------------------------- the refusals, and the boundary
check('a message of the wrong length is refused', '112 or 144' in refused(lambda: ep.decode('1' * 50)))
check('a sound recording cannot be read as a beacon',
      '2 channels' in refused(lambda: ep.beacons_in(__file__)) or 'WAV' in refused(lambda: ep.beacons_in(__file__))
      or 'not a' in refused(lambda: ep.beacons_in(__file__)), refused(lambda: ep.beacons_in(__file__))[:60])
check('a recording that is not there is refused', 'no such recording' in refused(lambda: ep.beacons_in('/nope.wav')))
check('noise alone has no frame in it, and it says that rather than inventing one',
      'synchronisation' in refused(lambda: ep.read_burst(
          (np.random.normal(0, 1, 48000) + 1j * np.random.normal(0, 1, 48000)).astype(np.complex64), 48000)))
src = open((REPO + '/share/epirb.py'), encoding='utf-8').read()
check('THE MODULE HAS NO TRANSMIT PATH: no iq builder, no txlib, no send',
      'import txlib' not in src and 'def send' not in src and 'np.exp(1j' not in src)
check('...and it says so at the top', 'RECEIVE ONLY' in src and 'barred list' in src)

print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
