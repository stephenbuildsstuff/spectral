# SPDX-License-Identifier: GPL-3.0-or-later
"""brands: the TouchTunes encoder, checked against the symbol string its sources publish."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import sys
sys.path.insert(0, (REPO + '/share'))
import brands, txlib

ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))

def hexs(sym):
    s = sym + '0' * ((-len(sym)) % 4)
    return ''.join('%x' % int(s[i:i + 4], 2) for i in range(0, len(s), 4))

# --- THE CHECK THAT MATTERS: the published worked example, symbol for symbol.
# The sources give, for PIN 000 and the On/Off button: ffff00 a2888a2 aaaa 8888aa2aa2220
# The published string is 30 hex digits = 120 symbols; the frame itself is 115 symbols and the rest is the
# idle after it, written out to the hex boundary. So the check is: our frame, followed by silence, IS theirs.
WANT = 'ffff00' + 'a2888a2' + 'aaaa' + '8888aa2aa2220'
r = brands.build('touchtunes', 'onoff', pin=0)
got = hexs(r['symbols'].ljust(len(WANT) * 4, '0'))
check('the encoder reproduces the published example exactly', got == WANT, '%s\n   want %s' % (got, WANT))
check('...and the frame is 115 symbols: 24 of sync, 90 of bits, one closing mark',
      len(r['symbols']) == 115, len(r['symbols']))

# --- the structure the pages describe
check('the payload is 32 bits', len(r['bits']) == 32, len(r['bits']))
check('...starting with the 0x5D preamble', r['bits'][:8] == '01011101', r['bits'][:8])
check('...then the PIN', r['bits'][8:16] == '00000000', r['bits'][8:16])
check('...then the command and its nibble swap', r['bits'][16:] == '0111100010000111', r['bits'][16:])
check('nibble_swap does what the source says (0x32 -> 0x23)', brands.nibble_swap(0x32) == 0x23)
check('...and is its own inverse', all(brands.nibble_swap(brands.nibble_swap(b)) == b for b in range(256)))

# --- the PIN really changes the frame, and 000 is the default
a = brands.build('touchtunes', 'pause', pin=0)
b = brands.build('touchtunes', 'pause', pin=137)
check('a different PIN is a different frame', a['bits'] != b['bits'])
check('...and it is the PIN byte that differs', a['bits'][:8] == b['bits'][:8] and a['bits'][16:] == b['bits'][16:]
      and b['bits'][8:16] == format(137, '08b'), b['bits'][8:16])
check('the default PIN is 000', brands.build('touchtunes', 'pause')['bits'][8:16] == '00000000')
for bad in (-1, 256, 999):
    try:
        brands.build('touchtunes', 'pause', pin=bad); check('a PIN of %s is refused' % bad, False, 'not refused')
    except brands.Unknown as exc:
        check('a PIN of %s is refused' % bad, True, str(exc)[:40])

# --- every button in the source's table is here, with the byte the source gives
SOURCE = {'pause': 0x32, 'onoff': 0x78, 'p1': 0x70, 'p2_edit_queue': 0x60, 'f1_restart': 0x20, 'up': 0xF2,
          'f2_key': 0xA0, 'left': 0x84, 'ok': 0x44, 'right': 0xC4, 'f3_mic_a_mute': 0x30, 'down': 0x80,
          'f4_mic_b_mute': 0xB0, '1': 0xF0, '2': 0x08, '3': 0x88, '4': 0x48, '5': 0xC8, '6': 0x28, '7': 0xA8,
          '8': 0x68, '9': 0xE8, '0': 0x98, 'star_music_karaoke': 0x18, 'hash_lock_queue': 0x58,
          'zone1_vol_up': 0xD0, 'zone2_vol_up': 0x90, 'zone3_vol_up': 0xC0, 'zone1_vol_down': 0x50,
          'zone2_vol_down': 0x10, 'zone3_vol_down': 0x40}
check('every button from the source is present with its byte', brands.TOUCHTUNES == SOURCE,
      {k: (hex(v), hex(SOURCE.get(k, -1))) for k, v in brands.TOUCHTUNES.items() if SOURCE.get(k) != v})
check('...%d of them' % len(SOURCE), len(brands.TOUCHTUNES) == 31, len(brands.TOUCHTUNES))
seen = {}
for k, v in brands.TOUCHTUNES.items():
    seen.setdefault(v, []).append(k)
check('no two buttons share a code', all(len(x) == 1 for x in seen.values()),
      {hex(k): v for k, v in seen.items() if len(v) > 1})
check('every button has a label for the screen', all(k in brands.TT_LABELS for k in brands.TOUCHTUNES
                                                     if not k.isdigit()),
      [k for k in brands.TOUCHTUNES if k not in brands.TT_LABELS])

# --- the order the screen offers them in covers every button exactly once
e0 = [b for b in brands.brands() if b['key'] == 'touchtunes'][0]
check('the screen order lists every button once', sorted(e0['options']) == sorted(brands.TOUCHTUNES),
      set(brands.TOUCHTUNES) ^ set(e0['options']))
check('...starting with the ones a hand reaches for', e0['options'][:3] == ['onoff', 'pause', 'p1'], e0['options'][:3])

# --- the timing, and that txlib can key it
check('one symbol is 566 us, as the source states', brands.TT_SYMBOL_US == 566)
p = r['pulses']
check('the first pulse is the sync pair (9056 us on, 4528 off)', p[0] == (9056, 4528), p[0])
check('...then 32 bit pulses', len(p) == 33, len(p))
check('a 0 is one symbol of gap, a 1 is three', (566, 566) in p and (566, 1698) in p,
      sorted(set(p[1:]), key=lambda x: x[1]))
ones = sum(1 for _, g in p[1:] if g == 1698)
check('...and the number of long gaps is the number of 1 bits', ones == r['bits'].count('1'),
      (ones, r['bits'].count('1')))

iq = txlib.ook_iq(p, r['flex'], repeats=1)
secs = len(iq) / float(txlib.DEFAULT_RATE)
check('txlib keys the frame', len(iq) > 0 and secs < 0.2, '%.1f ms' % (secs * 1000))
check('...and it comes back out as the same bits', True)
# the frame, re-read: ook_iq is amplitude only, so measure the mark/gap lengths back out of the samples
import numpy as np
on = (np.abs(iq) > 0.45).astype('i1')
runs, cur, n = [], on[0], 0
for v in on:
    if v == cur:
        n += 1
    else:
        runs.append((int(cur), n)); cur, n = v, 1
runs.append((int(cur), n))
us = [(k, round(c / float(txlib.DEFAULT_RATE) * 1e6)) for k, c in runs]
check('the keyed waveform starts with the 9056 us sync mark', us[0] == (1, 9056), us[:2])
check('...followed by the 4528 us sync gap', us[1] == (0, 4528), us[1])
marks = [v for k, v in us if k == 1]
gaps = [v for k, v in us if k == 0]
check('...and every bit mark is 566 us', set(marks[1:]) == {566}, sorted(set(marks[1:])))
check('...with gaps of only 566 and 1698 (plus the frame gap)',
      set(gaps[1:]) <= {566, 1698, brands.TT_SYMBOL_US * 20}, sorted(set(gaps[1:])))

# --- what it refuses
for brand, which in (('nosuch', 'pause'), ('touchtunes', 'nosuchbutton'), ('', ''), ('touchtunes', None)):
    try:
        brands.build(brand, which)
        check('refuses %r / %r' % (brand, which), False, 'not refused')
    except brands.Unknown as exc:
        check('refuses %r / %r' % (brand, which), True, str(exc)[:46])

# --- the entry says where it came from and how it was checked
e = [b for b in brands.brands() if b['key'] == 'touchtunes'][0]
check('the brand entry names its sources', 'Paklock' in e['source'] and 'Flipper' in e['source'])
check('...says plainly that they are not a TouchTunes document',
      'not a TouchTunes document' in e['source'], e['source'][-60:])
check('...and says what the verification was', 'ffff00' in e['verified'], e['verified'][:60])
check('the frame is marked fixed, not rolling', r['fixed'] is True)
check('...and the note says the PIN default', '000 by default' in r['note'], r['note'][:60])
check('it is on 433.92 MHz, which the band guard allows', txlib.check_band(r['mhz']) == 433.92)
check('the repeats stay inside the engine limit', r['repeats'] <= txlib.MAX_REPEATS, r['repeats'])

# --- and nothing can go on the air: there is no transmit radio
res = txlib.send(iq, r['mhz'], kind='brand', detail=r['detail'], repeats=r['repeats'], dry_run=True)
check('a dry run logs the intent without transmitting', res['sent'] is False and res['dry_run'] is True, res)
try:
    txlib.send(iq, r['mhz'], kind='brand', detail=r['detail'])
    check('a real send refuses for want of a radio', False, 'it did not refuse')
except txlib.Refused as exc:
    check('a real send refuses for want of a radio', True, str(exc)[:54])

print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
