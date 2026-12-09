# SPDX-License-Identifier: GPL-3.0-or-later
"""Job 356 (off the kit): Spectral's maker list (every IEEE block size, most specific first), Apple and Microsoft model
words, and access points' own WPS model (from the scan list and from Monitor). Made-up devices only.
Run: python3 test_makers356.py"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import gzip, os, sys, tempfile, time
sys.path.insert(0, (REPO + '/share'))
sys.path.insert(0, (REPO + '/test/flock'))
import radardetail as R  # noqa: E402
import flockwatch as FW  # noqa: E402
from framekit import rt, beacon, probe, ie, m, RATES  # noqa: E402

ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c); print(('PASS ' if c else 'FAIL ') + n + (' ' + str(i) if i != '' else ''))

# ---------------------------------------------------------------- the maker list
mk = R.makers()
check('the list loads: 40,000+ 24-bit, 6,000+ 28-bit, 11,000+ 36-bit blocks; dated', len(mk[6]) > 40000 and len(mk[7]) > 6000 and len(mk[9]) > 11000
      and R.makers_date() == '2026-11-18', (len(mk[6]), len(mk[7]), len(mk[9]), R.makers_date()))
check('a 24-bit block: 3c:22:fb is Apple', R.oui('3c:22:fb:00:00:02') == 'Apple, Inc.')
check("Flock Safety's own prefix is known now (the 2022 list did not have it)", R.oui('b4:1e:52:11:22:33') == 'Flock Safety')
check('a 28-bit block (MA-M): 00:55:DA:1x is KoolPOS, 00:55:DA:2x another maker', R.oui('00:55:da:1f:ff:ff') == 'KoolPOS Inc.'
      and R.oui('00:55:da:20:00:00').startswith('Beijing Connected'), (R.oui('00:55:da:1f:ff:ff'), R.oui('00:55:da:20:00:00')))
check('a 36-bit block (MA-S) inside 70:B3:D5', R.oui('70:b3:d5:00:1a:bc') == 'SOREDI touch systems GmbH', R.oui('70:b3:d5:00:1a:bc'))
check('an old 36-bit IAB block', R.oui('00:50:c2:00:00:01') not in (None, 'IEEE Registration Authority'), R.oui('00:50:c2:00:00:01'))
missing = next(p for p in ('70B3D5' + '%03X' % i for i in range(4096)) if p not in mk[9])
check('a split block whose small block is not listed: unknown, not "IEEE Registration Authority"',
      R.oui(missing[:6] + ':' + missing[6:]) is None, missing)
check('any address spelling: colons, dashes, none, lower or upper case', R.oui('3C-22-FB-00-00-02') == R.oui('3c22fb000002') == 'Apple, Inc.')
check('nonsense: None', R.oui('') is None and R.oui('zz:zz') is None)
check('short names for rows', R.short_name('Apple, Inc.') == 'Apple' and R.short_name('Liteon Technology Corporation') == 'Liteon'
      and R.short_name('Hon Hai Precision Ind. Co.,Ltd.') == 'Hon Hai Precision')
saved = R.MAKERS, R._mk, R._oui
R.MAKERS, R._mk, R._oui = '/nonexistent/macmakers.tsv.gz', None, None
check('the list missing: the system 24-bit list still answers', R.oui('3c:22:fb:00:00:02') == 'Apple, Inc.' and R.makers()[6] == {} and R.makers_date() == '')
d = tempfile.mkdtemp(); bad = os.path.join(d, 'bad.tsv.gz'); open(bad, 'wb').write(b'not gzip at all')
R.MAKERS, R._mk = bad, None
check('a damaged list: the same fallback, no error', R.oui('3c:22:fb:00:00:02') == 'Apple, Inc.')
R.MAKERS, R._mk, R._oui = saved
t = time.time(); R._mk = None; R.makers(); dt = time.time() - t
check('loading it takes well under a second here', dt < 1.0, round(dt, 3))
import wifisniff as WS  # noqa: E402
check('the Wi-Fi sniffer uses it too (most specific block; private addresses still marked)', WS.maker('70:b3:d5:00:1a:bc') == 'SOREDI touch systems GmbH'
      and WS.maker('3c:22:fb:00:00:02') == 'Apple, Inc.' and WS.maker('7a:12:34:56:78:9a') == 'private address (changes)')

# ---------------------------------------------------------------- Apple and Microsoft words
pair = lambda pid: bytes([0x01]) + pid.to_bytes(2, 'little') + bytes(20)
check('AirPods Pro 2 USB-C (0x2024, the ID MacRumors quotes)', R.apple_line(0x07, pair(0x2024)) == 'AirPods/Beats (pairing): AirPods Pro 2 USB-C (model 0x2024)', R.apple_line(0x07, pair(0x2024)))
check('all 16 checked models name themselves', all(R.APPLE_MODEL[p] in R.apple_line(0x07, pair(p)) for p in R.APPLE_MODEL) and len(R.APPLE_MODEL) == 16)
check('a model not in the list shows its code', R.apple_line(0x07, pair(0x2013)) == 'AirPods/Beats (pairing), model 0x2013 (not in the list)')
def adv(*fields): return ''.join(bytes([len(v) + 1, t]).hex() + v.hex() for t, v in fields)
def dev(raw, k='apple'):
    x = {'k': k, 'r': -50, 'first': 0, 'last': 1}
    R.note(x, {'k': 'ble', 'a': 'c0:00:00:00:00:01', 'r': -50, 't': k, 'at': 1, 'e': 0, 'd': raw}, 1)
    return x
pp = lambda pid: bytes([0x4C, 0x00, 0x07, 23]) + pair(pid)          # Apple's pairing message: type 0x07, 23 bytes
ap = dev(adv((0x01, b'\x1a'), (0xFF, pp(0x2014))))
check('the list word for AirPods Pro 2 (instead of "AirPods/Beats")', R.hint(ap) == 'AirPods Pro 2', R.hint(ap))
unk = dev(adv((0x01, b'\x1a'), (0xFF, pp(0x2099))))
check('...an unknown model keeps "AirPods/Beats"', R.hint(unk) == 'AirPods/Beats', R.hint(unk))
cdp = lambda dt: dev(adv((0xFF, bytes([0x06, 0x00, 0x01, 0x20 | dt, 0x20, 0x00]) + bytes(23))), 'ble')   # 31 bytes, as sent
check('Microsoft Connected Devices beacon: Windows laptop / Xbox One / Android device', [R.hint(cdp(15)), R.hint(cdp(1)), R.hint(cdp(8))] == ['Windows laptop', 'Xbox One', 'Android device'])
check('...a device type not in the list: "Microsoft beacon"', R.hint(cdp(3)) == 'Microsoft beacon')
p = R.describe('c0:00:00:00:00:01', cdp(15), 2, 1.0)
check('...its details line', ['Microsoft', 'Connected Devices beacon: Windows laptop (device type 15)'] in dict(p['sections'])['What it sends'], dict(p['sections'])['What it sends'])
sp = dev(adv((0x01, b'\x06'), (0xFF, bytes([0x06, 0x00, 0x03, 0x00, 0x80])), (0x09, b'Keyboard K1')), 'ble')
check('Swift Pair: the list word and the line', R.hint(sp) == 'Swift Pair' and ['Microsoft', 'Swift Pair: an accessory ready to pair with Windows'] in dict(R.describe('c0:00:00:00:00:01', sp, 2)['sections'])['What it sends'])
other = dev(adv((0x01, b'\x06'), (0xFF, bytes([0x06, 0x00, 0x09, 0x01]))), 'ble')
check('other Microsoft data: the company name as before', R.hint(other) == 'Microsoft', R.hint(other))

# ---------------------------------------------------------------- WPS: the scan list and the details
check('device types in words', R.wps_type('6-0050f204-1') == 'network equipment: access point' and R.wps_type('3-0050f204-5') == 'printer, scanner, fax or copier: all-in-one printer'
      and R.wps_type('7-00000000-1') == 'display' and R.wps_type('99-0050f204-1') == '' and R.wps_type('rubbish') == '')
check('the model for a row: the model name, else the device name; junk skipped', R.wps_model({'maker': 'TP-Link', 'model': 'Archer C7', 'modelno': '5.0'}) == 'Archer C7'
      and R.wps_model({'model': 'WPS', 'name': 'OfficeJet 3830'}) == 'OfficeJet 3830' and R.wps_model({'maker': 'X'}) == '' and R.wps_model(None) == '')
wifi = {'k': 'wifi', 'n': 'TestNet', 'r': -50, 'first': 0, 'last': 1, 'f': 2437,
        'x': {'wps': {'maker': 'NETGEAR, Inc.', 'model': 'R7000', 'modelno': 'R7000', 'name': 'R7000', 'type': '6-0050f204-1'}}}
check('a scanned access point: its row model', R.wifi_model(wifi) == 'R7000')
p = R.describe('a0:04:60:00:00:01', wifi, 2, 3.0)
w = dict(dict(p['sections'])['WPS (the access point says)'])
check('...its WPS section with the device type in words', w.get('Model') == 'R7000' and w.get('Device type') == 'network equipment: access point', w)
check('...its maker from the new list', dict(dict(p['sections'])['Address'])['Maker (from address)'] not in ('', None, 'not in the maker list'), dict(p['sections'])['Address'])

# ---------------------------------------------------------------- WPS in monitor mode (digi-flock)
def attr(t, v): return t.to_bytes(2, 'big') + len(v).to_bytes(2, 'big') + v
WPSIE = attr(0x104A, b'\x10') + attr(0x1044, b'\x02') + attr(0x1021, b'TP-Link') + attr(0x1023, b'Archer\x00 C7') + attr(0x1024, b'5.0') \
    + attr(0x1042, b'SERIAL-SECRET-123') + attr(0x1011, b'Archer C7 Router') + attr(0x1054, bytes([0, 6, 0x00, 0x50, 0xf2, 0x04, 0, 1])) \
    + attr(0x1047, bytes(range(16)))
els = [(221, b'\x00\x50\xf2\x04' + WPSIE[:30]), (221, b'\x00\x50\xf2\x04' + WPSIE[30:])]
got = FW.wps(els)
check("WPS read from two pieces: maker, model, number, device name, type, state, version; an AP's serial (job 358)", got == {'maker': 'TP-Link', 'model': 'Archer C7', 'modelno': '5.0',
      'name': 'Archer C7 Router', 'type': '6-0050f204-1', 'state': 'configured', 'ver': '1.0', 'serial': 'SERIAL-SECRET-123'}, got)
check('...never the UUID; never a client\'s serial number', '00010203' not in repr(got).replace('\\x', '') and 'serial' not in FW.wps(els, ap=False), FW.wps(els, ap=False))
check('...a cut-off attribute stops cleanly; no WPS: {}', FW.wps([(221, b'\x00\x50\xf2\x04' + attr(0x1021, b'ABC')[:5])]) == {} and FW.wps([(0, b'Net')]) == {})
check('...long values capped at 32 characters', len(FW.wps([(221, b'\x00\x50\xf2\x04' + attr(0x1023, b'M' * 60))])['model']) == 32)
out = []
FW.emit = out.append
wa = FW.Watch(0.25, 30, True)
def wbeacon(b, name, extra, sub=0x80):
    return rt(-55) + beacon(b, name, sub=sub) + b''.join(bytes([221, len(v)]) + v for v in extra)
wa.device(wbeacon('10:20:30:40:50:60', 'MyHomeWiFi', [b'\x00\x50\xf2\x04' + attr(0x1021, b'TP-Link') + attr(0x1023, b'Archer C7')]))
wa.device(wbeacon('10:20:30:40:50:60', 'MyHomeWiFi', [b'\x00\x50\xf2\x04' + attr(0x1021, b'TP-Link') + attr(0x1023, b'Archer C7')]))
wa.device(wbeacon('10:20:30:40:50:60', 'MyHomeWiFi', [b'\x00\x50\xf2\x04' + attr(0x1024, b'5.0')], sub=0x50))
check('Monitor: the WPS description comes with the access point; the same again within a second is not repeated',
      len(out) == 2 and out[0].get('w') == {'maker': 'TP-Link', 'model': 'Archer C7'}, out)
check('...a probe answer that adds the model number is sent at once, with everything known', len(out) == 2 and out[1].get('w') == {'maker': 'TP-Link', 'model': 'Archer C7', 'modelno': '5.0'}, out[1:])
out.clear()
wa.device(rt(-50) + probe('3c:22:fb:00:00:02', ie(0, b'') + RATES + bytes([221, 4 + 11]) + b'\x00\x50\xf2\x04' + attr(0x1021, b'HP Inc')))
check('a client that sends WPS in its probes: listed, without it (access points only)', len(out) == 1 and 'w' not in out[0], out)
wa.wsent['10:20:30:40:50:60'] = {'maker': 'TP-Link'}
wa.all = False
import io  # noqa: E402
sys.stdin = io.StringIO('all on\n')
wa.stdin_watch()
check('"all on"/"all off" start the WPS memory afresh', wa.wsent == {} and wa.all)

# ---------------------------------------------------------------- the page server
import radio_hub as H  # noqa: E402
fw = H.FlockWatch({})
fw.all = True
fw.add_dev({'a': '10:20:30:40:50:60', 't': 'ap', 'r': -50, 'n': 'MyHomeWiFi', 'w': {'maker': 'TP-Link', 'model': 'Archer C7', 'type': '6-0050f204-1'}})
fw.add_dev({'a': '10:20:30:40:50:60', 't': 'ap', 'r': -50, 'w': {'modelno': '5.0', 'serial': 'X1', 'type': 'bad type', 'name': 7}})
fw.add_dev({'a': '3c:22:fb:00:00:02', 't': 'client', 'r': -60, 'w': {'model': 'Leak'}})
fw.add_dev({'a': '0a:00:00:00:00:09', 't': 'ap', 'r': -62, 'n': '', 'w': {'maker': 'NETGEAR, Inc.', 'model': 'R7000'}})
dv = fw.devs['10:20:30:40:50:60']
check('the page server keeps an AP\'s WPS description, merged; only known keys, text values, a well-formed type',
      dv.get('w') == {'maker': 'TP-Link', 'model': 'Archer C7', 'type': '6-0050f204-1', 'modelno': '5.0', 'serial': 'X1'}, dv.get('w'))
check("...a client's too (its device name and model: job 358), but never a serial number", fw.devs['3c:22:fb:00:00:02'].get('w') == {'model': 'Leak'})
L = {x['key']: x for x in fw.devices()}
h1, c1, p1 = L[H.FlockWatch.key('10:20:30:40:50:60')], L[H.FlockWatch.key('3c:22:fb:00:00:02')], L[H.FlockWatch.key('0a:00:00:00:00:09')]
check('rows: the model ("md"); a private-address AP takes its maker from WPS', h1.get('md') == 'Archer C7' and 'md' not in c1
      and p1.get('md') == 'R7000' and p1['h'] == 'NETGEAR', (h1, p1))
pd = fw.detail(h1['key'])
sec = dict(pd['sections'])
check('details: the WPS model section second, the device type in words, the maker from the address', list(sec)[:2] == ['Heard in monitor mode', 'Model (the access point says, WPS)']
      and dict(sec['Model (the access point says, WPS)']).get('Device type') == 'network equipment: access point'
      and 'Maker' in dict(sec['Address']), list(sec))      # an access point's maker row ("Maker" since job 357)
H.PRESENCE = '/nonexistent/digi-presence-listen'
H.motionmod = None
rd = H.Radar({})
rd.devs = {'a0:04:60:00:00:01': dict(wifi, first=time.time(), last=time.time())}
e = rd.snapshot()['devs'][0]
check('the radar\'s own scan rows carry the model too', e.get('md') == 'R7000', e)
print('ALL PASS' if ok else 'SOME FAILED'); sys.exit(0 if ok else 1)
