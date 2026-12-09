# SPDX-License-Identifier: GPL-3.0-or-later
"""Job 357 (off the kit): an access point on an address it set itself (stephenbuildsstuff's Ubiquiti AP showed as "private (random:
phones change it often)" with no maker). Its maker: a brand's own vendor tag in its beacons; else the maker block its
address was made from (unique match), sure when another network of the same access point is heard; nothing for a phone
hotspot by name. Made-up addresses only (72:d7:9a:... follows the pattern of stephenbuildsstuff's AP, not his address).
Run: python3 test_ap357.py"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import io, sys, time
sys.path.insert(0, (REPO + '/share'))
sys.path.insert(0, (REPO + '/test/flock'))
import radardetail as R  # noqa: E402
import flockwatch as FW  # noqa: E402
from framekit import rt, beacon, probe, ie, RATES  # noqa: E402

ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c); print(('PASS ' if c else 'FAIL ') + n + (' ' + str(i) if i != '' else ''))

U = '72:d7:9a:00:00:e7'                                  # a UniFi-style address: Ubiquiti's 68:d7:9a with the first byte changed
check('the block an access point address was made from: 72:d7:9a -> Ubiquiti 68:d7:9a (the only block ending d7:9a)', R.derived(U) == ('68:d7:9a', 'Ubiquiti Inc'), R.derived(U))
check('...a fixed address is not "derived"', R.derived('68:d7:9a:00:00:e6') is None)
mk = R.makers()
none = next('%s:%s:%s:00:00:01' % ('7a', x[:2].lower(), x[2:].lower()) for x in ('%04X' % i for i in range(65536)) if not R._dx.get(x))
many = next('%s:%s:%s:00:00:01' % ('7a', x[:2].lower(), x[2:].lower()) for x, v in R._dx.items() if len(v) > 1)
check('...no block, or several blocks: no guess', R.derived(none) is None and R.derived(many) is None, (none, many))
m, how, sure = R.ap_maker(U, ['0050f2', '8cfdf0'])
check('only standard and chip tags, no other network heard: Ubiquiti?, a guess, saying why it can be wrong', m == 'Ubiquiti Inc' and not sure
      and how.startswith('a guess') and '68:d7:9a' in how and 'hotspot' in how, how)
m, how, sure = R.ap_maker(U, ['0050f2'], sib=1)
check('...another network of the same access point heard: sure', m == 'Ubiquiti Inc' and sure and 'another network' in how, how)
m, how, sure = R.ap_maker(U, ['0050f2', '002722'])
check("...Ubiquiti's own tag in its beacons: sure, both reasons", m == 'Ubiquiti Inc' and sure and "own tag" in how and '68:d7:9a' in how, how)
m, how, sure = R.ap_maker('9a:12:34:56:78:9a', ['0017f2', '0050f2'], name='Kit test iPhone')
check("an iPhone hotspot: Apple, by Apple's tag in its beacons", m == 'Apple, Inc.' and sure and "Apple's own tag" in how, how)
m, how, sure = R.ap_maker(U, [], name='Galaxy S24 0042')
check('a network named like a phone hotspot: no block guess', m is None and 'phone hotspot' in how, how)
m, how, sure = R.ap_maker('68:d7:9a:00:00:e6')
check('a fixed access point address: its block, sure', m == 'Ubiquiti Inc' and sure and how == 'from its address')
tl = R.tag_list(['0050f2', '8cfdf0', '002722', '506f9a', 'nonsense'])
check('vendor tags in words: standard, chip, brand; nonsense skipped', [(n, k) for o, n, k in tl] == [('WMM/WPS', 'standard'), ('Qualcomm Inc.', 'chip'),
      ('Ubiquiti Inc', 'brand'), ('Wi-Fi Alliance', 'standard')], tl)
wifi = {'k': 'wifi', 'n': 'AP1', 'r': -48, 'first': 0, 'last': 1, 'f': 5785, 'x': {}}
p = R.describe(U, dict(wifi, _sib=0), 2, 2.4)
a = dict(dict(p['sections'])['Address'])
check('a scanned access point on its own address: the kind in words (not "random"), the maker as a guess', a.get('Kind', '').startswith('set by the access point itself')
      and a.get('Maker') == 'Ubiquiti Inc?' and a.get('How it is known', '').startswith('a guess'), a)
p = R.describe(U, dict(wifi, _sib=1), 2, 2.4)
check('...with its other network in the scan: sure', dict(dict(p['sections'])['Address']).get('Maker') == 'Ubiquiti Inc'
      and 'another network' in dict(dict(p['sections'])['Address']).get('How it is known', ''), dict(dict(p['sections'])['Address']))

# ---------------------------------------------------------------- digi-flock: vendor tags in Monitor
out = []
FW.emit = out.append
w = FW.Watch(0.25, 30, True)
def tagged(b, name, tags, sub=0x80):
    return rt(-48) + beacon(b, name, sub=sub) + b''.join(bytes([221, len(t)]) + t for t in tags)
WMM = bytes.fromhex('0050f2020101000003a4000027a4000042435e0062322f00')
QCA = bytes.fromhex('8cfdf00101020100')
UBNT = bytes.fromhex('00272201020304')
w.device(tagged(U, 'AP1', [WMM, QCA]))
w.device(tagged(U, 'AP1', [WMM, QCA]))
w.device(tagged(U, 'AP1', [UBNT], sub=0x50))
check('Monitor: the vendor tags come with the access point; the same again within a second is not repeated', len(out) == 2 and out[0].get('v') == ['0050f2', '8cfdf0'], out[:1])
check('...a probe answer with a new tag is sent at once, with all known', len(out) == 2 and out[1].get('v') == ['002722', '0050f2', '8cfdf0'], out[1:])
out.clear()
w.device(rt(-50) + probe('3c:22:fb:00:00:02', ie(0, b'') + RATES + bytes([221, len(QCA)]) + QCA))
check("a client's vendor tags come too (job 358: everything it broadcasts)", len(out) == 1 and out[0].get('v') == ['8cfdf0'], out)
sys.stdin = io.StringIO('all off\n')
w.stdin_watch()
check('"all off" forgets them', w.vsent == {})

# ---------------------------------------------------------------- the page server
import radio_hub as H  # noqa: E402
fw = H.FlockWatch({})
fw.all = True
fw.add_dev({'a': U, 't': 'ap', 'r': -48, 'n': 'AP1', 'ch': 157, 'v': ['0050f2', '8cfdf0', 'bad!', 7]})
fw.add_dev({'a': '3c:22:fb:00:00:02', 't': 'client', 'r': -60, 'v': ['0017f2']})
check('the page server keeps vendor tags (valid OUIs only), a client\'s too (job 358)', fw.devs[U].get('v') == ['0050f2', '8cfdf0'] and fw.devs['3c:22:fb:00:00:02'].get('v') == ['0017f2'], fw.devs[U].get('v'))
row = {x['key']: x for x in fw.devices()}[H.FlockWatch.key(U)]
check('its row: maker "Ubiquiti?" (a guess), no prefix (its address is its own)', row['h'] == 'Ubiquiti?' and row['p'] == '', row)
pd = fw.detail(row['key'])
ad = dict(dict(pd['sections'])['Address'])
check('its details: kind in words (not "random: phones"), maker with the reason, vendor tags', ad['Kind'].startswith('set by the access point itself')
      and ad['Maker'] == 'Ubiquiti Inc?' and ad['How it is known'].startswith('a guess')
      and ad['Vendor tags (in its beacons)'] == 'WMM/WPS (standard); Qualcomm Inc. (chip)', ad)
fw.add_dev({'a': '6a:d7:9a:00:00:e6', 't': 'ap', 'r': -55, 'n': 'AP1', 'ch': 6})       # the same access point's 2.4 GHz network
row = {x['key']: x for x in fw.devices()}[H.FlockWatch.key(U)]
check('its other network heard too: "Ubiquiti" (sure)', row['h'] == 'Ubiquiti', row)
check('...and the details say why', 'another network' in dict(dict(fw.detail(row['key'])['sections'])['Address'])['How it is known'])
dv = {x['key']: x for x in fw.devices()}[H.FlockWatch.key('3c:22:fb:00:00:02')]
check('a client keeps its maker word as before', dv['h'] == 'Apple', dv)
H.PRESENCE = '/nonexistent/digi-presence-listen'
H.motionmod = None
rd = H.Radar({})
t = time.time()
rd.devs = {U: dict(wifi, n='', first=t, last=t)}
e = rd.snapshot()['devs'][0]
check('the scan: a hidden network on an address it set itself gets "Ubiquiti?" in its row', e['h'] == 'Ubiquiti?', e)
d2 = rd.detail(e['key'])
check('...and its details the same reasoning', dict(dict(d2['sections'])['Address']).get('Maker', '').startswith('Ubiquiti Inc?'), dict(d2['sections'])['Address'])
print('ALL PASS' if ok else 'SOME FAILED'); sys.exit(0 if ok else 1)
