# SPDX-License-Identifier: GPL-3.0-or-later
"""Job 358 (off the kit; stephenbuildsstuff: "we need all available information possible on these different devices when scanning and
selecting"; he approved probe names, the network a device is on, device names and access points' serial numbers).
Made-up frames only. Run: python3 test_info358.py"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import io, sys, time
sys.path.insert(0, (REPO + '/share'))
sys.path.insert(0, (REPO + '/test/flock'))
import radardetail as R  # noqa: E402
import flockwatch as FW  # noqa: E402
from framekit import rt, ie, m, RATES  # noqa: E402

ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c); print(('PASS ' if c else 'FAIL ') + n + (' ' + str(i) if i != '' else ''))

BC = m('ff:ff:ff:ff:ff:ff')
def mgmt(sub, a1, a2, a3, body): return bytes([sub, 0]) + bytes(2) + m(a1) + m(a2) + m(a3) + bytes(2) + body
def beacon2(b, ssid, tsf, bi, cap, ies, sub=0x80, dst='ff:ff:ff:ff:ff:ff'):
    return mgmt(sub, dst, b, b, tsf.to_bytes(8, 'little') + bi.to_bytes(2, 'little') + cap.to_bytes(2, 'little') + ie(0, ssid.encode()) + ies)
def attr(t, v): return t.to_bytes(2, 'big') + len(v).to_bytes(2, 'big') + v
UP = (2 * 86400 + 3 * 3600) * 1000000
RSN = ie(48, bytes.fromhex('0100' '000fac04' '0100' '000fac04' '0200' '000fac02' '000fac08' '8000'))
IES = (ie(3, bytes([36])) + ie(5, bytes([0, 3, 0, 0])) + ie(7, b'US ' + bytes([36, 8, 23])) + ie(11, bytes([5, 0, 30, 0, 0]))
       + ie(45, bytes(26)) + ie(61, bytes([36, 0x05]) + bytes(20)) + ie(191, bytes(12)) + ie(192, bytes([1, 42, 0, 0, 0]))
       + ie(255, bytes([35]) + bytes(20)) + RSN + ie(70, bytes(5)) + ie(54, bytes(3)) + ie(127, bytes([0, 0, 0x08, 0, 0, 0, 0, 0x40]))
       + ie(107, bytes([0x13])) + ie(71, bytes([3])) + ie(221, bytes.fromhex('506f9a10') + b'\x10') + ie(221, bytes.fromhex('506f9a16') + bytes(3))
       + ie(221, bytes.fromhex('506f9a1c') + bytes(7)) + ie(221, bytes.fromhex('0050f204') + attr(0x1042, b'SN-AP-0001') + attr(0x1057, b'\x01')))
AP = '10:20:30:40:50:60'
fr = beacon2(AP, 'TestNet', UP, 100, 0x0411, IES)
x = FW.ap_info(fr, FW.F.mgmt(fr)[4])
check('beacon: channel, country, DTIM, stations and busy, width (VHT 80), standards', x.get('ch') == '36' and x.get('cc') == 'US' and x.get('dtim') == 3
      and x.get('sta') == '5' and x.get('util') == '30' and x.get('w') == 80 and x.get('std') == ['HT', 'VHT', 'HE'], x)
check('...security as the scan list writes it: RSN, CCMP, PSK + SAE; PMF optional', x.get('sec') == {'RSN': {'Version': '1', 'Group cipher': 'CCMP',
      'Pairwise ciphers': 'CCMP', 'Authentication suites': 'PSK SAE'}} and x.get('pmf') == 'optional', x.get('sec'))
check('...beacon interval, capability words, its clock', x.get('bi') == '100' and x.get('cap') == 'ESS Privacy ShortSlotTime (0x0411)' and x.get('up') == 2 * 86400 + 3 * 3600, (x.get('bi'), x.get('cap'), x.get('up')))
check('...802.11k/v/r, interworking (free public, internet), several networks, Passpoint, MBO, OWE transition', all(x.get(k) for k in ('rm', 'btm', 'ft', 'mbssid', 'hs20', 'mbo', 'owet'))
      and x.get('iw') == 3 and x.get('inet') is True, {k: x.get(k) for k in ('rm', 'btm', 'ft', 'iw', 'inet', 'mbssid', 'hs20', 'mbo', 'owet')})
wpa = ie(221, bytes.fromhex('0050f201' '0100' '0050f202' '0100' '0050f202' '0100' '0050f202'))
x2 = FW.ap_info(beacon2(AP, 'Old', 0, 100, 0x0011, wpa), [(221, bytes.fromhex('0050f201' '0100' '0050f202' '0100' '0050f202' '0100' '0050f202'))])
check('an old WPA network: TKIP, PSK', x2.get('sec') == {'WPA': {'Version': '1', 'Group cipher': 'TKIP', 'Pairwise ciphers': 'TKIP', 'Authentication suites': 'PSK'}}, x2.get('sec'))
eht = [(255, bytes([106, 0x01, 0, 0, 0, 0, 0x04, 0, 0]))]
check('EHT operation: 320 MHz, Wi-Fi 7', FW.ap_info(b'', eht + [(255, bytes([108]) + bytes(10))]) == {'w': 320, 'std': ['EHT']}, FW.ap_info(b'', eht))
net = R.wifi_lines({'n': 'TestNet', 'f': R.chan_freq(x['ch']), 'x': x})[1:] + R.ap_more(x)
nd = dict(net)
check('in words: channel 36 (5 GHz), Wi-Fi 6, WPA2/WPA3-Personal, 80 MHz, 5 stations, US, busy 12 %', nd.get('Channel', '').startswith('36 (5 GHz')
      and nd.get('Standard') == 'Wi-Fi 6' and nd.get('Security') == 'WPA2/WPA3-Personal, CCMP' and nd.get('Width') == '80 MHz' and nd.get('Stations on it') == '5'
      and nd.get('Country') == 'US' and nd.get('Channel busy') == '12 %', nd)
check('...and the rest: PMF, DTIM, roaming help, kind of network, Passpoint, Enhanced Open, MBO, several networks, up for 2 days 3 h',
      nd.get('Protected management frames') == 'optional' and nd.get('DTIM (wake-up beacons)') == 'every 3 beacons'
      and nd.get('Roaming help') == '802.11k (neighbor lists), 802.11v (steering), 802.11r (fast roaming)' and nd.get('Kind of network') == 'public, free, with internet'
      and 'Passpoint (Hotspot 2.0)' in nd and 'Enhanced Open' in nd and 'MBO / OCE' in nd and 'Several networks' in nd
      and nd.get('Up for (its clock)', '').startswith('2 days 3 h 00 min'), nd)
check('standards in words', R.std_words(['HT', 'VHT', 'HE']) == 'Wi-Fi 6 (also 5 and 4)' and R.std_words([]) == 'older Wi-Fi (a/b/g)' and R.std_words(['HT']) == 'Wi-Fi 4')

# ---------------------------------------------------------------- digi-flock: what it sends
out = []
FW.emit = out.append
w = FW.Watch(0.25, 30, True)
w.device(rt(-45) + fr)
o = out[-1]
check('an access point: network info ("x"), its WPS with the serial number and setup locked', o.get('x', {}).get('std') == ['HT', 'VHT', 'HE']
      and o.get('w') == {'serial': 'SN-AP-0001', 'locked': 'yes'} and o['fc'] == 1, o)
out.clear()
w.device(rt(-45) + fr)
check('...within a second: no line, no second reading', out == [])
w.xt[AP] -= 6
w.dlast[AP] -= 2
w.device(rt(-45) + fr)
check('...after 5 s it reads again, but the same network info is not sent again (frames counted)', len(out) == 1 and 'x' not in out[0] and out[0]['fc'] == 2, out)
out.clear()
w.xt[AP] -= 6
w.xsent[AP] = (w.xsent[AP][0], w.xsent[AP][1] - 31)
w.dlast[AP] -= 2
w.device(rt(-45) + fr)
check('...every 30 s it is sent again (its clock and load move)', len(out) == 1 and 'x' in out[0], out)
P2P = bytes.fromhex('506f9a09') + bytes([13]) + (17 + 4 + 10).to_bytes(2, 'little') + bytes(6) + bytes(2) + bytes(8) + bytes([0]) + attr(0x1011, b'Galaxy S24')
WPSC = bytes.fromhex('0050f204') + attr(0x1011, b'DESKTOP-4F2A') + attr(0x1021, b'Dell Inc.') + attr(0x1023, b'XPS 13') + attr(0x1042, b'CLIENT-SERIAL')
probe = lambda src, ssid, extra=b'': mgmt(0x40, 'ff:ff:ff:ff:ff:ff', src, 'ff:ff:ff:ff:ff:ff', ie(0, ssid) + RATES + ie(45, bytes(26)) + ie(191, bytes(12)) + ie(255, bytes([35]) + bytes(20)) + extra)
out.clear()
PH = '7a:12:34:56:78:9a'
w.device(rt(-40) + probe(PH, b'HomeNet', ie(221, P2P)))
w.dlast[PH] -= 2
w.device(rt(-40) + probe(PH, b'WorkNet'))
w.device(rt(-40) + probe(PH, b'HomeNet'))
check('a phone: the names it asks for, one by one, each new one at once', [x.get('p') for x in out] == [['HomeNet'], ['HomeNet', 'WorkNet']], out)
check('...its standards and its Wi-Fi Direct name', out[0].get('cs') == ['HT', 'VHT', 'HE'] and out[0].get('w') == {'name': 'Galaxy S24'}, out[0])
out.clear()
LP = '3c:22:fb:00:00:05'
w.device(rt(-50) + probe(LP, b'', ie(221, WPSC)))
check("a laptop's WPS in its probes: name, maker, model; never its serial number", out and out[0].get('w') == {'name': 'DESKTOP-4F2A', 'maker': 'Dell Inc.', 'model': 'XPS 13'}, out)
out.clear()
data = lambda ta, ra: bytes([0x08, 0x01]) + bytes(2) + m(ra) + m(ta) + m(ra) + bytes(2) + bytes(8)
w.device(rt(-50) + data(LP, AP))
check('its traffic to an access point: "b" (the network it is on)', out and out[0].get('b') == AP, out)
out.clear()
w.device(rt(-50) + data(LP, AP))
check('...not repeated within a second', out == [])
w.device(rt(-50) + mgmt(0x00, '10:20:30:40:50:61', LP, '10:20:30:40:50:61', bytes(4) + ie(0, b'Other')))
check('...joining another one: sent at once', out and out[-1].get('b') == '10:20:30:40:50:61', out)
sys.stdin = io.StringIO('all off\n')
w.stdin_watch()
check('"all off" forgets everything it sent', not any((w.xsent, w.psent, w.bsent, w.csent, w.fc)))

# ---------------------------------------------------------------- the page server
import radio_hub as H  # noqa: E402
fw = H.FlockWatch({})
fw.all = True
bad = dict(x, cc='u$', w=999, std=['HT', 'XX'], sec={'RSN': {'Version': '1', 'Evil': 'x'}}, dtim='3', junk=1, inet='yes')
fw.add_dev({'a': AP, 't': 'ap', 'r': -45, 'n': 'TestNet', 'x': bad, 'w': {'serial': 'SN-AP-0001', 'locked': 'yes'}, 'fc': 7})
d = fw.devs[AP]
check('the page server keeps only well-formed network info', 'cc' not in d['x'] and 'w' not in d['x'] and 'std' not in d['x'] and d['x']['sec'] == {'RSN': {'Version': '1'}}
      and 'dtim' not in d['x'] and 'junk' not in d['x'] and 'inet' not in d['x'] and d['x'].get('ch') == '36' and d['frames'] == 7, d['x'])
fw.add_dev({'a': AP, 't': 'ap', 'r': -45, 'n': 'TestNet', 'x': x})
fw.add_dev({'a': LP, 't': 'client', 'r': -50, 'b': AP, 'cs': ['HT', 'VHT', 'HE'], 'p': ['HomeNet', 'WorkNet'],
            'w': {'name': 'DESKTOP-4F2A', 'maker': 'Dell Inc.', 'model': 'XPS 13', 'serial': 'LEAK', 'locked': 'yes'}})
fw.add_dev({'a': PH, 't': 'client', 'r': -40, 'b': AP})
check("a client's serial number and setup lock are never kept", 'serial' not in fw.devs[LP]['w'] and 'locked' not in fw.devs[LP]['w'], fw.devs[LP]['w'])
row = {e['key']: e for e in fw.devices()}
check("rows: a client's model and name stay out of its row (details only)", 'md' not in row[H.FlockWatch.key(LP)] and row[H.FlockWatch.key(LP)]['h'] == 'Apple', row[H.FlockWatch.key(LP)])
pd = fw.detail(H.FlockWatch.key(AP))
sec = dict(pd['sections'])
check("an access point's details: network, devices talking to it, its model/serial (WPS), signal, address, kept", list(sec) == ['Heard in monitor mode',
      'Network (its beacons say)', 'Devices talking to it', 'Model (the access point says, WPS)', 'Signal', 'Address', 'Kept'], list(sec))
check('...network rows from its beacons; frames heard', dict(sec['Network (its beacons say)']).get('Security') == 'WPA2/WPA3-Personal, CCMP'
      and dict(sec['Heard in monitor mode']).get('Frames heard', '').startswith('7 '), sec['Network (its beacons say)'][:3])
check('...2 devices talking to it, with their makers', dict(sec['Devices talking to it'])['In the last minute'] in ('2: Apple 1, random address 1', '2: random address 1, Apple 1'), sec['Devices talking to it'])
check('...its serial number (stephenbuildsstuff approved, job 358)', dict(sec['Model (the access point says, WPS)']).get('Serial number') == 'SN-AP-0001')
cd = fw.detail(H.FlockWatch.key(LP))
cs = dict(cd['sections'])
check("a laptop's details: connected to the access point and network, networks it asks for, its Wi-Fi, its own description", list(cs) == ['Heard in monitor mode',
      'Connected to', 'Networks it asks for', 'Wi-Fi it can do (its probes say)', 'Device (it says, WPS / Wi-Fi Direct)', 'Signal', 'Address', 'Kept'], list(cs))
check('...TestNet via 10:20:30:40:50:60; HomeNet, WorkNet; Wi-Fi 6; DESKTOP-4F2A by Dell; titled by its name', dict(cs['Connected to'])['Network'] == 'TestNet'
      and dict(cs['Connected to'])['Access point'].startswith(AP) and dict(cs['Networks it asks for'])['By name'] == 'HomeNet, WorkNet'
      and dict(cs['Wi-Fi it can do (its probes say)'])['Standards'] == 'Wi-Fi 6 (also 5 and 4)' and dict(cs['Device (it says, WPS / Wi-Fi Direct)'])['Device name'] == 'DESKTOP-4F2A'
      and cd['name'] == 'DESKTOP-4F2A', cs['Connected to'])
# a sibling on the maker's fixed address names an access point whose own address fits several blocks
R.derived('02:00:00:00:00:00')                          # builds the index
many = next(k for k, v in R._dx.items() if len(v) > 1)
amb = '7a:%s:%s:00:00:01' % (many[:2].lower(), many[2:].lower())
fix = '%s:%s:%s:00:00:00' % (R._dx[many][0][:2].lower(), many[:2].lower(), many[2:].lower())
check('an address that fits several blocks: no guess alone', R.ap_maker(amb, (), 0)[0] is None)
mk_, how_, sure_ = R.ap_maker(amb, (), 1, '', fix)
check('...with another network of it on a fixed address: that maker, sure', mk_ == R.oui(fix) and sure_ and 'own address' in how_, (mk_, how_))
fw.add_dev({'a': amb, 't': 'ap', 'r': -50, 'n': 'Guest'})
fw.add_dev({'a': fix, 't': 'ap', 'r': -50, 'n': 'Main'})
row = {e['key']: e for e in fw.devices()}[H.FlockWatch.key(amb)]
check('...in Monitor rows too', row['h'] == H.short_maker(R.oui(fix)), row)
H.PRESENCE = '/nonexistent/digi-presence-listen'
H.motionmod = None
rd = H.Radar({})
t = time.time()
rd.devs = {amb: {'k': 'wifi', 'n': '', 'r': -50, 'first': t, 'last': t, 'f': 2437, 'x': {}},
           fix: {'k': 'wifi', 'n': 'Main', 'r': -50, 'first': t, 'last': t, 'f': 2437, 'x': {}}}
e = {x_['n'] or 'hidden': x_ for x_ in rd.snapshot()['devs']}['hidden']
check('...and in the scan: the hidden one named by its sibling', e['h'] == H.short_maker(R.oui(fix)), e)
check('...its details say how', 'own address' in dict(dict(rd.detail(e['key'])['sections'])['Address']).get('How it is known', ''))
print('ALL PASS' if ok else 'SOME FAILED'); sys.exit(0 if ok else 1)
