# SPDX-License-Identifier: GPL-3.0-or-later
"""brands: transmit frames for specific, named devices - built from a published protocol and checked against it.

The sub-GHz transmit engine (`txlib`) can key any OOK frame. What it cannot do is know what a particular remote
expects, which is what makes a PortaPack's app list useful: TouchTunes, Security+, a key fob. This module holds
one entry per device family, and the rule for adding one is:

  **the frame must be reproduced from a stated protocol, and the test must check it against something the source
  published** - a symbol string, a capture, a worked example. A table of button names with no way to check the
  bits is not a protocol; it is a guess with a brand on it.

Each entry says where it came from and how it was verified, in the entry itself, so the next person can judge it.
Nothing here transmits: it builds pulses for `txlib`, which applies the band guard, the time cap and the audit
log, and which has no radio to transmit with until the LimeSDR Micro is fitted.
"""
import re

SYM_RE = re.compile(r'^[01]+$')


class Unknown(Exception):
    """No such brand, command, or option. Nothing is built."""


# --------------------------------------------------------------------------------------------- TouchTunes
# Source: two community pages, agreeing with each other and with a PUBLISHED SYMBOL STRING that this encoder
# reproduces exactly (see test/brands/test_brands.py):
#
#   https://github.com/Paklock/HackRF1/blob/master/TouchTunes.md
#       433.92 MHz, ASK/OOK, "Protocol: NEC", "Symbol Rate: 1766", "Symbol Period: 566us",
#       "Short(0): 10", "Long (1): 1000", frame "{SYNC} {PREAMBLE} {PIN} {COMMAND} {TAIL}",
#       sync "0xFFFF00", preamble "0x5D", PIN "0x00-0xFF", and the command byte doubled with the second copy
#       nibble-reversed ("Pause 0x32 will translate to 0x3223"). It also publishes a worked example:
#       "Command: Pin 000 - On/Off" -> "ffff00 a2888a2 aaaa 8888aa2aa2220".
#   https://gist.github.com/jimilinuxguy/6069b14af5ed9e4de8553b44f6dd21fa
#       the same frequency (433920000) with Flipper's Ook650Async preset, as a RAW capture of the Pause button.
#
# Decoding that published example symbol by symbol gives, after a 16-symbol mark and an 8-symbol gap:
#   01011101 00000000 01111000 10000111 + a final mark
#   = 0x5D       PIN 0x00   CMD 0x78    CMD nibble-swapped 0x87
# which is exactly what the page describes, MSB first, as pulse-distance bits (mark + short gap = 0, mark +
# long gap = 1). So: one symbol = 566 us, a 0 is mark+1 symbol gap, a 1 is mark+3 symbols gap.
#
# What the sources do NOT say, and this module therefore does not claim: how many times a real remote repeats a
# frame, the gap between repeats, or the receiver's tolerance. The defaults below are stated as our choice.
TT_SYMBOL_US = 566
TT_SYNC_MARKS = 16                  # 0xFFFF as literal symbols
TT_SYNC_GAPS = 8                    # 0x00 as literal symbols
TT_PREAMBLE = 0x5D
TT_FREQ_MHZ = 433.92
TT_PIN_MAX = 255
TT_REPEATS = 4                      # our choice, not the source's: four frames, as a hand-held remote sends
TOUCHTUNES = {
    'pause': 0x32, 'onoff': 0x78, 'p1': 0x70, 'p2_edit_queue': 0x60, 'f1_restart': 0x20,
    'up': 0xF2, 'f2_key': 0xA0, 'left': 0x84, 'ok': 0x44, 'right': 0xC4, 'f3_mic_a_mute': 0x30,
    'down': 0x80, 'f4_mic_b_mute': 0xB0,
    '1': 0xF0, '2': 0x08, '3': 0x88, '4': 0x48, '5': 0xC8, '6': 0x28, '7': 0xA8, '8': 0x68, '9': 0xE8, '0': 0x98,
    'star_music_karaoke': 0x18, 'hash_lock_queue': 0x58,
    'zone1_vol_up': 0xD0, 'zone2_vol_up': 0x90, 'zone3_vol_up': 0xC0,
    'zone1_vol_down': 0x50, 'zone2_vol_down': 0x10, 'zone3_vol_down': 0x40,
}
# The order the screen shows them in: what a hand reaches for first, not alphabetical.
TT_ORDER = ['onoff', 'pause', 'p1', 'p2_edit_queue', 'f1_restart',
            'zone1_vol_up', 'zone1_vol_down', 'zone2_vol_up', 'zone2_vol_down', 'zone3_vol_up', 'zone3_vol_down',
            'up', 'down', 'left', 'right', 'ok',
            'f2_key', 'f3_mic_a_mute', 'f4_mic_b_mute', 'star_music_karaoke', 'hash_lock_queue',
            '1', '2', '3', '4', '5', '6', '7', '8', '9', '0']
TT_LABELS = {
    'onoff': 'On / off', 'pause': 'Pause', 'p1': 'P1 priority play', 'p2_edit_queue': 'P2 / edit queue',
    'f1_restart': 'F1 restart', 'up': 'Up', 'down': 'Down', 'left': 'Left', 'right': 'Right', 'ok': 'OK',
    'f2_key': 'F2 key', 'f3_mic_a_mute': 'F3 mute mic A', 'f4_mic_b_mute': 'F4 mute mic B',
    'star_music_karaoke': '* music / karaoke', 'hash_lock_queue': '# lock queue',
    'zone1_vol_up': 'Zone 1 volume up', 'zone2_vol_up': 'Zone 2 volume up', 'zone3_vol_up': 'Zone 3 volume up',
    'zone1_vol_down': 'Zone 1 volume down', 'zone2_vol_down': 'Zone 2 volume down',
    'zone3_vol_down': 'Zone 3 volume down',
}


def nibble_swap(byte):
    """0x32 -> 0x23: the second copy of the command byte, as the source describes it."""
    return ((byte & 0x0F) << 4) | ((byte >> 4) & 0x0F)


def tt_bits(cmd, pin=0):
    """The 32 payload bits of a TouchTunes frame, MSB first: preamble, PIN, command, command nibble-swapped."""
    if not 0 <= int(pin) <= TT_PIN_MAX:
        raise Unknown('the PIN must be 0 to %d' % TT_PIN_MAX)
    out = ''
    for byte in (TT_PREAMBLE, int(pin), int(cmd) & 0xFF, nibble_swap(int(cmd) & 0xFF)):
        out += format(byte & 0xFF, '08b')
    return out


def tt_symbols(cmd, pin=0):
    """The whole frame as literal symbols ('1' = carrier on for one symbol), which is the form the source
    published and the form the test checks."""
    sym = '1' * TT_SYNC_MARKS + '0' * TT_SYNC_GAPS
    for b in tt_bits(cmd, pin):
        sym += '1' + ('000' if b == '1' else '0')
    return sym + '1'                    # the final mark the source shows as its {TAIL}


def tt_pulses(cmd, pin=0):
    """[(mark_us, gap_us), ...] for one frame: the sync pair, then the 32 bits as pulse-distance."""
    s = TT_SYMBOL_US
    out = [(TT_SYNC_MARKS * s, TT_SYNC_GAPS * s)]
    for b in tt_bits(cmd, pin):
        out.append((s, s * 3 if b == '1' else s))
    return out


def _tt_build(which, pin=0, repeats=None):
    key = str(which or '').lower().replace(' ', '_').replace('-', '_')
    if key not in TOUCHTUNES:
        raise Unknown('TouchTunes has no button called %r' % str(which)[:24])
    cmd = TOUCHTUNES[key]
    pin = int(pin or 0)
    return {'brand': 'touchtunes', 'what': key, 'label': TT_LABELS.get(key, key.replace('_', ' ')),
            'mhz': TT_FREQ_MHZ, 'pulses': tt_pulses(cmd, pin), 'bits': tt_bits(cmd, pin),
            'symbols': tt_symbols(cmd, pin),
            'flex': {'m': 'OOK_PPM', 's': TT_SYMBOL_US, 'l': TT_SYMBOL_US * 3,
                     'g': TT_SYMBOL_US * 20},            # our inter-frame gap: 20 symbols of quiet
            'repeats': TT_REPEATS if repeats is None else int(repeats),
            'detail': 'TouchTunes %s, PIN %03d' % (TT_LABELS.get(key, key), pin),
            'fixed': True,
            'note': 'A TouchTunes remote sends a fixed code with a 3-digit PIN (000 by default), so the same '
                    'frame works every time. The jukebox must be in range and listening on 433.92 MHz.'}


# --------------------------------------------------------------------------------------------- the registry
BRANDS = {
    'touchtunes': {
        'label': 'TouchTunes jukebox',
        'mhz': TT_FREQ_MHZ,
        'what': 'The bar jukebox remote: volume by zone, pause, skip to a priority play, and the keypad.',
        'options': TT_ORDER,
        'labels': TT_LABELS,
        'pin': True,
        'source': 'Paklock/HackRF1 TouchTunes.md and a Flipper RAW capture (jimilinuxguy). Community '
                  'reverse-engineering, not a TouchTunes document.',
        'verified': 'This encoder reproduces, symbol for symbol, the worked example those pages publish '
                    '(PIN 000, On/Off): ffff00 a2888a2 aaaa 8888aa2aa2220.',
        'build': _tt_build,
    },
}


def brands():
    """What this kit can build a frame for, for the screen."""
    return [{'key': k, 'label': v['label'], 'mhz': v['mhz'], 'what': v['what'], 'pin': bool(v.get('pin')),
             'options': v['options'], 'labels': v.get('labels') or {}, 'source': v['source'],
             'verified': v['verified']} for k, v in sorted(BRANDS.items())]


def build(brand, which, **opts):
    """One frame for a named device, ready for txlib.ook_iq. Raises Unknown rather than guessing."""
    b = BRANDS.get(str(brand or '').lower())
    if not b:
        raise Unknown('this kit has no frames for %r' % str(brand)[:24])
    r = b['build'](which, **opts)
    if not SYM_RE.match(r['symbols']):
        raise Unknown('the frame did not come out as symbols')          # a guard on our own code
    r['source'], r['verified'] = b['source'], b['verified']
    return r
