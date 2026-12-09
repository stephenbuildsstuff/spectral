# SPDX-License-Identifier: GPL-3.0-or-later
"""flocksig: the Flock signatures and scores, on made-up frames and adverts (off the kit). Run: python3 test_flocksig.py"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import os, sys
sys.path.insert(0, (REPO + '/share'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import flocksig as F  # noqa: E402
from framekit import m, ie, rt, probe, beacon, data, assoc, rts, RATES, WILD, PATTERN  # noqa: E402,F401

ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c); print(('PASS ' if c else 'FAIL ') + n + (' ' + str(i) if i != '' else ''))

def hit(buf):
    r = F.from_radio(buf)
    return (r[0], F.level(r[0]), r[2], r[3], r[5]) if r else None

# --- probe requests (the strong 2026 sign) ---
h = hit(rt(-58) + probe('70:c9:4e:11:22:33', WILD))
check('wildcard probe from a Flock prefix: 62, high', h and h[0] == 62 and h[1] == 'high' and h[3] == 'probe', h)
check('...the signal comes from radiotap', h and h[4] == -58, h)
h = hit(rt() + probe('70:c9:4e:11:22:33', PATTERN))
check('+ the IE pattern: 80', h and h[0] == 80, h)
check('IE pattern tolerates IEs between its parts', F.ie_pattern(F.ies(PATTERN)))
check('IE pattern needs every part', not F.ie_pattern(F.ies(ie(0, b'') + ie(127, bytes(8)) + ie(45, bytes(26)))))
check('wildcard probe from a phone (private, random address): nothing', hit(rt() + probe('7a:12:34:56:78:9a', WILD)) is None)
check('wildcard probe from an unrelated maker: nothing', hit(rt() + probe('00:1b:63:01:02:03', WILD)) is None)
h = hit(rt() + probe('70:c9:4e:11:22:33', ie(0, b'Home') + RATES))
check('directed probe from a Flock prefix: 40, probable', h and h[0] == 40 and h[1] == 'probable', h)
h = hit(rt() + probe('00:03:7f:12:34:56', WILD))
check("wildcard probe from the camera radio maker's prefix: 20, low", h and h[0] == 20 and h[1] == 'low', h)
h = hit(rt() + probe('00:03:7f:50:00:01', WILD))
check('factory-default address: 55, probable', h and h[0] == 55, h)
h = hit(rt() + probe('82:6b:f2:00:00:01', WILD))
check('the deliberately kept private prefix 82:6b:f2 still counts', h and h[0] == 62, h)

# --- beacons / probe responses ---
h = hit(rt() + beacon('10:20:30:40:50:60', 'Flock-AB12CD'))
check('beacon "Flock-AB12CD" (Flock- + 6 hex, the provisioning hotspot): 60, high', h and h[0] == 60 and h[1] == 'high' and h[3] == 'beacon', h)
h = hit(rt() + beacon('10:20:30:40:50:60', 'Flock-AB12'))
check('beacon "Flock-AB12" (other Flock- names): 32, probable', h and h[0] == 32 and h[1] == 'probable', h)
h = hit(rt() + beacon('02:11:22:33:44:55', 'Flock Camera net.'))
check('"Flock Camera net." on a private address: 57', h and h[0] == 57, h)
h = hit(rt() + beacon('70:c9:4e:aa:bb:cc', 'MyHomeWiFi'))
check('ordinary network on a Flock-prefix AP: 20, low (smart-home modules are not flagged)', h and h[0] == 20 and h[1] == 'low', h)
check('ordinary network, ordinary AP: nothing', hit(rt() + beacon('10:20:30:40:50:60', 'MyHomeWiFi')) is None)
h = hit(rt() + beacon('10:20:30:40:50:60', 'SomeNet', sub=0x50, dst='70:c9:4e:11:22:33'))
check('an AP answering a Flock prefix: 18, keyed on the camera', h and h[0] == 18 and h[2] == '70:c9:4e:11:22:33' and h[3] == 'answer', h)
h = hit(rt(-71, tsft=True) + probe('70:c9:4e:11:22:33', WILD))
check('radiotap with an 8-byte-aligned TSFT field', h and h[0] == 62 and h[4] == -71, h)
h = hit(rt(-50, fcs=True) + probe('70:c9:4e:11:22:33', PATTERN) + b'\xde\xad\xbe\xef')
check('FCS at the end is cut off before the IEs', h and h[0] == 80, h)
check('not radiotap: nothing', F.from_radio(b'\x01' + bytes(40)) is None)
check('a data frame: nothing', hit(rt() + bytes([0x08, 0]) + bytes(30)) is None)

# --- hidden networks, Flock's own prefix, any traffic (job 350) ---
h = hit(rt() + beacon('70:c9:4e:aa:bb:cc', ''))
check('hidden network (no name) on a Flock prefix: 40, probable', h and h[0] == 40 and h[1] == 'probable' and h[3] == 'hidden', h)
r = F.from_radio(rt() + beacon('70:c9:4e:aa:bb:cc', '\x00\x00\x00\x00'))
check('...a name of NUL bytes is hidden too, and no name is passed on', r and r[0] == 40 and r[3] == 'hidden' and r[4] == '', r)
h = hit(rt() + beacon('b4:1e:52:aa:bb:cc', ''))
check("hidden network on Flock's own registered prefix b4:1e:52: 40 + 40 = 80", h and h[0] == 80, h)
check('hidden network on an ordinary address: nothing', hit(rt() + beacon('10:20:30:40:50:60', '')) is None)
check('a named network on a Flock prefix stays weak (20)', F.ssid_match('Kitchen Plug', '70:c9:4e:aa:bb:cc')[0] == 20)
check("the radar's list (iw prints a NUL name as \\x00): hidden, 40", F.ssid_match('\\x00\\x00\\x00', '70:c9:4e:aa:bb:cc')[0] == 40)
h = hit(rt(-66) + data('70:c9:4e:11:22:33', '10:20:30:40:50:60'))
check('data frame from a Flock prefix: 20, low, keyed on it', h and h[0] == 20 and h[1] == 'low' and h[2] == '70:c9:4e:11:22:33' and h[3] == 'traffic' and h[4] == -66, h)
h = hit(rt() + data('10:20:30:40:50:60', '70:c9:4e:11:22:33'))
check('data frame sent to a Flock prefix: 20, keyed on the receiver', h and h[0] == 20 and h[2] == '70:c9:4e:11:22:33', h)
check('data between ordinary devices: nothing', hit(rt() + data('10:20:30:40:50:60', '10:20:30:40:50:61')) is None)
check('a group address is no device', hit(rt() + data('10:20:30:40:50:60', '71:c9:4e:00:00:01')) is None)
h = hit(rt() + data('b4:1e:52:01:02:03', '10:20:30:40:50:60'))
check("traffic from Flock's own prefix: 20 + 40 = 60, high on its own", h and h[0] == 60 and h[1] == 'high', h)
h = hit(rt() + assoc('70:c9:4e:11:22:33', '10:20:30:40:50:60'))
check('association request from a Flock prefix: 20 (traffic)', h and h[0] == 20 and h[3] == 'traffic', h)
check('control frames are ignored (an RTS from a Flock prefix)', hit(rt() + rts('70:c9:4e:11:22:33', '10:20:30:40:50:60')) is None)
check('a damaged frame (bad FCS) is ignored, even a camera probe', F.from_radio(rt(bad=True) + probe('70:c9:4e:11:22:33', PATTERN)) is None)
h = hit(rt() + probe('b4:1e:52:11:22:33', WILD))
check("wildcard probe from Flock's own prefix: 62 + 40, capped at 100", h and h[0] == 100, h)
s, w = F.ble_match('', [], 'a4:cf:12:01:02:03', True)
check('Bluetooth public address with a Flock prefix: 20', s == 20, w)
check('...a random address: its prefix means nothing', F.ble_match('', [], 'a4:cf:12:01:02:03', False)[0] == 0)
check("...Flock's own prefix: 60", F.ble_match('', [], 'b4:1e:52:01:02:03', True)[0] == 60)

# --- job 352: what the other open-source detectors know that we did not ---
for p in ('04:0d:84', 'f0:82:c0', '1c:34:f1', '38:5b:44', '94:34:69', 'b4:e3:f9'):
    h = hit(rt() + probe(p + ':11:22:33', WILD))
    check('new prefix %s (the "FS Ext Battery" series): wildcard probe 62' % p, h and h[0] == 62, h)
for p in ('00:f4:8d', 'd0:39:57', 'e8:d0:fc', 'e0:0a:f6'):
    h = hit(rt() + probe(p + ':11:22:33', WILD))
    check('module-maker prefix %s: weak only (20)' % p, h and h[0] == 20 and h[1] == 'low', h)
for name, want in (('Flock', 32), ('FlockOS', 32), ('flocksafety-guest', 32), ('Flock-1A2B3C', 60), ('FLOCK-1a2b3c', 60),
                   ('test_flck', 60), ('my_test_flck_net', 60), ('Flock Camera net.', 45), ('Starbucks', 0)):
    check('network name %r: %d' % (name, want), F.ssid_match(name, '10:20:30:40:50:60')[0] == want, F.ssid_match(name, '10:20:30:40:50:60'))
import uuid  # noqa: E402
def u128(text): return uuid.UUID(text).bytes[::-1]
def adv(*fields): return ''.join(bytes([len(v) + 1, t]).hex() + v.hex() for t, v in fields)
s_, w_ = F.ble_match('', [adv((0x07, u128('00003100-0000-1000-8000-00805f9b34fb') + u128('00003200-0000-1000-8000-00805f9b34fb')))])
check('Raven services sent as full 128-bit UUIDs: 45 (was 0)', s_ == 45 and '0x3100 (GPS)' in w_[0][0], w_)
s_, w_ = F.ble_match('', [adv((0x07, u128('00001800-0000-1000-8000-00805f9b34fb')))])
check('...an ordinary standard service in 128-bit form: nothing', s_ == 0, w_)
check('Bluetooth name "FS-1A2B": 35', F.ble_match('FS-1A2B', [])[0] == 35)
check('Bluetooth name "FS-Galaxy" (not hex): nothing', F.ble_match('FS-Galaxy', [])[0] == 0)
check('Bluetooth name "Raven-0042": 35', F.ble_match('Raven-0042', [])[0] == 35)
check('Bluetooth name "DfuTarg": weak (20)', F.ble_match('DfuTarg', [])[0] == 20)
s_, w_ = F.ble_match('', [adv((0xFF, bytes([0xC8, 0x09]) + b'TN72023022000771'))])
check('0x09C8 with a "TN" serial in its data: 45 + 35 = 80, high', s_ == 80 and F.level(s_) == 'high', w_)
check('...a TN serial under another maker ID: nothing', F.ble_match('', [adv((0xFF, bytes([0x4C, 0x00]) + b'TN72023022000771'))])[0] == 0)
s_, w_ = F.ble_match('', [adv((0x07, u128('00001530-1212-efde-1523-785feabcd123')))])
check("Nordic's firmware-update service: weak (20)", s_ == 20, w_)
h = hit(rt() + bytes([0x08, 0x02]) + bytes(2) + m('10:20:30:40:50:61') + m('10:20:30:40:50:60') + m('70:c9:4e:11:22:33') + bytes(2) + bytes(8))
check('a Flock prefix in the third address (data from the access point, sent by it): 20', h and h[0] == 20 and h[2] == '70:c9:4e:11:22:33', h)

# --- Bluetooth ---
def adv(*fields): return ''.join(bytes([len(v) + 1, t]).hex() + v.hex() for t, v in fields)
s, w = F.ble_match('', [adv((0x01, b'\x06'), (0xFF, bytes([0xC8, 0x09, 1, 2, 3])))])
check('maker ID 0x09C8: 45, probable', s == 45 and F.level(s) == 'probable', w)
s, w = F.ble_match('FS Ext Battery', [])
check('name "FS Ext Battery": 35', s == 35, w)
s, w = F.ble_match('', [adv((0x09, b'Penguin-1234567890'), (0xFF, bytes([0xC8, 0x09])))])
check('name in the advert + maker ID: 80, high', s == 80 and F.level(s) == 'high', w)
s, w = F.ble_match('', [adv((0x03, bytes([0x00, 0x31, 0x00, 0x32])))])
check('Raven services 0x3100 + 0x3200: 45', s == 45 and '0x3100 (GPS)' in w[0][0], w)
s, w = F.ble_match('', [adv((0x03, bytes([0x50, 0x31])))])
check('a service in the Raven range only: 20, low', s == 20 and F.level(s) == 'low', w)
gatt = bytes.fromhex('e8ccbb38' + '1234' + '5678' + '9abc' + 'def012345678')[::-1]
s, w = F.ble_match('', [adv((0x07, gatt))])
check('the Flock accessory service (128-bit): 45', s == 45, w)
s, w = F.ble_match('', [adv((0x01, b'\x1a'), (0xFF, bytes([0x4C, 0x00, 0x10, 0x05])))])
check('an Apple device: nothing', s == 0 and w == [], w)
s, w = F.ble_match('1234567890', [])
check('a bare 10-digit serial name: 20, low', s == 20, w)
s, w = F.ble_match('', ['zz-not-hex'])
check('a bad advert is ignored', s == 0)

# --- names and levels ---
check('levels: 29 low, 30 probable, 60 high', (F.level(29), F.level(30), F.level(60)) == ('low', 'probable', 'high'))
check('network name contains "penguin" (published; may also hit home networks)', F.ssid_match('Penguin Home')[0] == 32)
check('scores are capped at 100', F._total([['a', 62], ['b', 55]]) == 100)
s, w = F.with_cross(45, [['maker', 45]])
check('a Bluetooth sign near a Wi-Fi sign: +20 (45 -> 65, high)', s == 65 and F.level(s) == 'high' and w[-1][1] == 20, w)
check('...nothing to add to no sign at all', F.with_cross(0, []) == (0, []))
check('...still capped at 100', F.with_cross(95, [['x', 95]])[0] == 100)
print('ALL PASS' if ok else 'SOME FAILED'); sys.exit(0 if ok else 1)
