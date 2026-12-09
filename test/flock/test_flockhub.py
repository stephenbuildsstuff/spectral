# SPDX-License-Identifier: GPL-3.0-or-later
"""radio_hub's Flock option (off the kit). FlockWatch runs digi-flock on made-up frames (DIGI_FLOCK_FAKE) and keeps
only the matches; the radar tags its own devices from their names and adverts (+20 for a Bluetooth sign while a Wi-Fi
sign was heard in the last minute); the details. The one-at-a-time rules are checked by the page test.
Run: python3 test_flockhub.py"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import hashlib, os, sys, tempfile, time
sys.path.insert(0, (REPO + '/share'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import radio_hub as H  # noqa: E402
from framekit import rt, probe, beacon, WILD, PATTERN  # noqa: E402

ok = True
def check(n, c, i=''):
    global ok; ok = ok and bool(c); print(('PASS ' if c else 'FAIL ') + n + (' ' + str(i) if i != '' else ''))
def until(fn, secs=8):
    t = time.time()
    while time.time() - t < secs:
        if fn():
            return True
        time.sleep(0.1)
    return False

d = tempfile.mkdtemp()
frames = os.path.join(d, 'air.hex')
with open(frames, 'w') as f:
    for b in (rt(-61) + probe('70:c9:4e:11:22:33', PATTERN), rt(-40) + probe('7a:12:34:56:78:9a', WILD),
              rt(-70) + beacon('02:11:22:33:44:55', 'Flock Camera net.'), rt(-50) + beacon('10:20:30:40:50:60', 'MyHomeWiFi')):
        f.write(b.hex() + '\n')
tool = os.path.join(d, 'digi-flock')
with open(tool, 'w') as f:
    f.write(('#!/bin/sh\nDIGI_FLOCK_FAKE=%s exec /usr/bin/python3 ' + REPO + '/share/flockwatch.py "$@"\n') % frames)
os.chmod(tool, 0o755)
H.FLOCK_TOOL = tool

# ---------------------------------------------------------------- the probe watch (FlockWatch + digi-flock)
notes = []
fw = H.FlockWatch(dict(os.environ))
fw.note = notes.append
okk, msg = fw.start()
check('the probe watch starts', okk and 'monitor mode' in msg, msg)
check('it reaches "on" and hears the two Flock signs', until(lambda: fw.state == 'on' and len(fw.snapshot()['hits']) == 2), (fw.state, fw.msg))
s = fw.snapshot()
by = {h['key']: h for h in s['hits']}
cam = by.get(hashlib.sha1(b'fl:70:c9:4e:11:22:33').hexdigest()[:10])
hot = by.get(hashlib.sha1(b'fl:02:11:22:33:44:55').hexdigest()[:10])
check('the camera: 80, high, its signal and a rough distance, heard by its probes', cam and cam['s'] == 80 and cam['lv'] == 'high'
      and cam['r'] == -61 and cam['m'] > 0 and cam['src'] == 'probe' and cam['id'] == '2233', cam)
check('the hotspot: 57, probable, with its name', hot and hot['s'] == 57 and hot['lv'] == 'probable' and hot['n'] == 'Flock Camera net.', hot)
check('strongest first', s['hits'][0]['s'] == 80)
check('the snapshot carries no full address, only the maker prefix', not any(':' in str(v) for h in s['hits'] for k, v in h.items() if k not in ('why', 'p'))
      and all(len(h['p']) == 8 for h in s['hits']) and cam['p'] == '70:c9:4e', s['hits'][0])
check('installed, state on, seconds counting', s['installed'] and s['state'] == 'on' and s['secs'] >= 0)
check('a second start is refused while it runs', fw.start()[0] is False)
check('a probable or high match in the last minute', fw.strong_recent(time.time()))
check("the snapshot lists the channels it hopped (once the 5 s stay on the camera's channel is over)", until(lambda: len(fw.snapshot()['hop']) >= 5, 10), fw.snapshot()['hop'])
p = fw.detail(cam['key'])
check('details: FLOCK?, kind flock, the Flock match first', p and p['title'] == 'FLOCK?' and p['k'] == 'flock' and p['sections'][0][0] == 'Flock match', p and p['sections'][0])
rows = dict((l, v) for l, v in p['sections'][0][1]) if p else {}
check('...its level and each sign with its points', rows.get('Level') == 'HIGH (80 of 100)' and any(l.startswith('Sign (+62)') for l in rows)
      and any(l.startswith('Sign (+18)') for l in rows), list(rows))
sec = dict(p['sections']) if p else {}
check('...how it was heard, its signal, its address and prefix (the kit screen only)', 'Heard' in sec and 'Signal' in sec and
      dict(sec['Address'])['Address'] == '70:c9:4e:11:22:33' and dict(sec['Address'])['Prefix'].startswith('70:c9:4e')
      and dict(sec['Heard'])['How'].startswith('its probes'), sec.get('Address'))
check('...and a signal history', isinstance(p['hist'], list) and len(p['hist']) >= 1)
check('an unknown key: no details', fw.detail('0123456789') is None)
check('stop: the watch winds down', fw.stop() and until(lambda: fw.state == 'off' and not fw.running()), fw.state)
check('the page line was told: on and off', any(n.startswith('Flock probe watch: on') for n in notes) and 'Flock probe watch: off' in notes, notes)
check('a second stop does nothing', fw.stop() is False)

# ---------------------------------------------------------------- what FlockWatch keeps from digi-flock's lines
fw2 = H.FlockWatch({})
for bad in ({'a': 'zz:zz', 's': 50}, {'a': '70:c9:4e:00:00:01', 's': True}, {'a': '70:c9:4e:00:00:01', 's': 0},
            {'a': '70:c9:4e:00:00:01', 's': 150}, {'a': '70:c9:4e:00:00:01', 's': '60'}):
    fw2.add(bad)
check('bad lines are ignored (address, score type and range)', fw2.hits == {}, fw2.hits)
fw2.add({'a': '70:C9:4E:00:00:01', 's': 40, 'why': [['x', 40], 'bad', ['y', 'z']], 'r': -60, 'ch': 6, 'src': 'probe'})
fw2.add({'a': '70:c9:4e:00:00:01', 's': 20, 'why': [['weaker', 20]], 'r': -70, 'ch': True, 'src': 'answer'})
h = fw2.hits.get('70:c9:4e:00:00:01')
check('kept per address (lower case), strongest score and its reasons, smoothed signal', h and h['s'] == 40 and h['why'] == [['x', 40]]
      and h['src'] == 'probe' and h['cnt'] == 2 and -70 < h['r'] < -60 and h['ch'] == 6, h)
h['last'] = time.time() - 121
check('a match not heard for 2 minutes leaves', fw2.snapshot()['hits'] == [] and fw2.hits == {})
for i in range(205):
    fw2.add({'a': '70:c9:4e:00:%02x:%02x' % (i // 256, i % 256), 's': 40})
check('at most 200 kept (the oldest makes room)', len(fw2.hits) == 200 and '70:c9:4e:00:00:00' not in fw2.hits)

# ---------------------------------------------------------------- the radar's own devices
H.motionmod = None                     # no movement layer here
H.PRESENCE = '/nonexistent/digi-presence-listen'   # snapshot() starts no listener
radar = H.Radar({})
now = time.time()
def dev(k, n='', ads=(), r=-60):
    e = {'k': k, 'first': now, 'last': now, 'r': r}
    if n:
        e['n'] = n
    if ads:
        e['ads'] = [[x, now] for x in ads]
    return e
def adv(*fields): return ''.join(bytes([len(v) + 1, t]).hex() + v.hex() for t, v in fields)
MAKER, BATT, APPLE, RAVENISH = 'c1:00:00:00:00:01', 'c1:00:00:00:00:02', 'c1:00:00:00:00:03', 'c1:00:00:00:00:04'
radar.devs = {
    MAKER: dev('ble', ads=[adv((0x01, b'\x06'), (0xFF, bytes([0xC8, 0x09, 1, 2])))]),     # maker ID 0x09C8: 45
    BATT: dev('ble', 'FS Ext Battery'),                                                    # a battery module's name: 35
    APPLE: dev('apple', ads=[adv((0x01, b'\x1a'), (0xFF, bytes([0x4C, 0, 0x10, 5])))]),   # nothing
    RAVENISH: dev('ble', ads=[adv((0x03, bytes([0x50, 0x31])))]),                          # a Raven-range service: 20, low
    '0a:aa:bb:cc:dd:ee': dev('wifi', 'TestNet'),                                           # nothing
    '70:c9:4e:aa:bb:cc': dev('wifi', 'HomeNet'),                                           # a Flock prefix only: 20, low
}
key = lambda a: hashlib.sha1(a.encode()).hexdigest()[:10]
R = radar.snapshot()
check('Flock off: no tags, the option reported off', not any('fl' in e for e in R['devs']) and R['flock']['on'] is False
      and R['flock']['ok'] is True and R['flock']['probe']['state'] == 'off', R['flock'])
check('Flock off: no Flock section in the details', radar.detail(key(MAKER))['sections'][0][0] != 'Flock match')
radar.flock_on = True
R = radar.snapshot()
fl = {e['key']: e.get('fl') for e in R['devs']}
check('maker ID 0x09C8: 45, probable', fl[key(MAKER)] and fl[key(MAKER)]['s'] == 45 and fl[key(MAKER)]['lv'] == 'probable', fl[key(MAKER)])
check('"FS Ext Battery": 35, probable', fl[key(BATT)] and fl[key(BATT)]['s'] == 35, fl[key(BATT)])
check('an Apple device and an ordinary network: no tag', fl[key(APPLE)] is None and fl[key('0a:aa:bb:cc:dd:ee')] is None)
check('weak signs are tagged low (the page keeps them quiet)', fl[key(RAVENISH)]['lv'] == 'low' and fl[key('70:c9:4e:aa:bb:cc')]['s'] == 20)
radar.devs['02:11:22:33:44:66'] = dev('wifi', 'Flock-AB12CD', r=-75)                         # 32 + 12 (private address) = 44
R = radar.snapshot()
fl = {e['key']: e.get('fl') for e in R['devs']}
check('the "Flock-AB12CD" network (Flock- + 6 hex): 60 + 12 = 72, high, no bonus for itself', fl[key('02:11:22:33:44:66')]['s'] == 72, fl[key('02:11:22:33:44:66')])
check('with a Wi-Fi sign close by in time, Bluetooth signs get +20 (maker ID: 65, high)', fl[key(MAKER)]['s'] == 65 and fl[key(MAKER)]['lv'] == 'high'
      and fl[key(MAKER)]['why'][-1] == ['a Wi-Fi Flock sign was heard in the last minute', 20], fl[key(MAKER)])
check('...the battery name 55; the low one 40; not the networks', fl[key(BATT)]['s'] == 55 and fl[key(RAVENISH)]['s'] == 40 and fl[key('70:c9:4e:aa:bb:cc')]['s'] == 20)
p = radar.detail(key(MAKER))
check('details: the Flock match on top, with the same score as the list', p['sections'][0][0] == 'Flock match' and dict(p['sections'][0][1])['Level'] == 'HIGH (65 of 100)', p['sections'][0])
check('...the device details follow', len(p['sections']) > 1 and p['title'])
check('no Flock section for a device without a sign', radar.detail(key(APPLE))['sections'][0][0] != 'Flock match')
radar.devs[BATT]['n'] = 'Galaxy Buds'
R = radar.snapshot()
check('a new name is checked again (the cache follows it)', not any(e['key'] == key(BATT) and 'fl' in e for e in R['devs']))
radar.devs[RAVENISH]['last'] = time.time() - 41
R = radar.snapshot()
check('a device not heard for 40 s leaves, and its cached check too', RAVENISH not in radar.devs and RAVENISH not in radar.flock_cache)
for i in range(100):
    radar.devs['d0:00:00:00:%02x:%02x' % (i // 256, i % 256)] = dev('ble', r=-40)
radar.devs[MAKER]['r'] = -97
R = radar.snapshot()
check('more than 80 devices: Flock matches are never cut off the list (80 nearest + the 3 tagged further out)',
      any(e['key'] == key(MAKER) and 'fl' in e for e in R['devs']) and len(R['devs']) == 83 and all('fl' in e for e in R['devs'][80:]), len(R['devs']))
del radar.devs['02:11:22:33:44:66']
R = radar.snapshot()
check('the Wi-Fi sign gone: no bonus', [e['fl']['s'] for e in R['devs'] if e['key'] == key(MAKER)] == [45])
radar.flock.add({'a': '70:c9:4e:11:22:33', 's': 62, 'why': [['wildcard probe', 62]], 'r': -60})
R = radar.snapshot()
check("a probe watch match counts as the Wi-Fi sign too", [e['fl']['s'] for e in R['devs'] if e['key'] == key(MAKER)] == [65])
check('...and is in the snapshot (probe hits)', R['flock']['probe']['hits'] and R['flock']['probe']['hits'][0]['s'] == 62)
check('...and its details come from the probe watch', radar.detail(H.FlockWatch.key('70:c9:4e:11:22:33'))['k'] == 'flock')
radar.flock_on = False
R = radar.snapshot()
check('Flock off again: no tags', not any('fl' in e for e in R['devs']))
# job 350: hidden networks, public Bluetooth addresses, the address prefix for the list
radar.flock_on = True
radar.flock = H.FlockWatch({})                 # no probe-watch match this time
for a in [a for a in radar.devs if a.startswith('d0:')]:
    del radar.devs[a]
radar.devs['70:c9:4e:aa:bb:dd'] = dev('wifi')                          # a hidden network (no name) on a Flock prefix
radar.devs['a4:cf:12:01:02:03'] = dict(dev('ble'), at=0)               # a public Bluetooth address with a Flock prefix
radar.devs['a4:cf:12:01:02:04'] = dict(dev('ble'), at=1)               # the same prefix on a random address
R = radar.snapshot()
fl = {e['key']: e.get('fl') for e in R['devs']}
check('a hidden network on a Flock prefix: 40, probable, with its prefix', fl[key('70:c9:4e:aa:bb:dd')] and fl[key('70:c9:4e:aa:bb:dd')]['s'] == 40
      and fl[key('70:c9:4e:aa:bb:dd')]['p'] == '70:c9:4e', fl[key('70:c9:4e:aa:bb:dd')])
check('a public Bluetooth address with a Flock prefix: weak, +20 near the Wi-Fi sign (40)', fl[key('a4:cf:12:01:02:03')] and fl[key('a4:cf:12:01:02:03')]['s'] == 40
      and fl[key('a4:cf:12:01:02:03')]['p'] == 'a4:cf:12', fl[key('a4:cf:12:01:02:03')])
check('...a random Bluetooth address: no tag (its prefix means nothing)', fl[key('a4:cf:12:01:02:04')] is None)
check('Bluetooth signs keep no prefix when the address is random', 'p' not in fl[key(MAKER)], fl[key(MAKER)])

# ---------------------------------------------------------------- Monitor (job 355): every Wi-Fi device, in memory only
import json, subprocess
from framekit import data_from_ap, assoc, ie, RATES  # noqa: E402
air2 = os.path.join(d, 'air2.hex')
with open(air2, 'w') as f:
    for b in (rt(-61) + probe('70:c9:4e:11:22:33', PATTERN), rt(-40) + probe('7a:12:34:56:78:9a', ie(0, b'SecretHomeNet') + RATES),
              rt(-70) + beacon('02:11:22:33:44:55', 'Flock Camera net.'), rt(-50) + beacon('10:20:30:40:50:60', 'MyHomeWiFi'),
              rt(-72) + beacon('70:c9:4e:aa:bb:01', ''), rt(-58) + data_from_ap('10:20:30:40:50:70', '3c:22:fb:00:00:01'),
              rt(-66) + assoc('3c:22:fb:00:00:02', '10:20:30:40:50:60')):
        f.write(b.hex() + '\n')
tool2 = os.path.join(d, 'digi-flock-all')
with open(tool2, 'w') as f:
    f.write(('#!/bin/sh\nDIGI_FLOCK_FAKE=%s exec /usr/bin/python3 ' + REPO + '/share/flockwatch.py "$@"\n') % air2)
os.chmod(tool2, 0o755)
H.FLOCK_TOOL = tool2
K = H.FlockWatch.key
notes = []
fm = H.FlockWatch(dict(os.environ)); fm.note = notes.append
okk, msg = fm.start(all_=True)
check('Monitor: monitor mode starts with every device', okk and fm.all, msg)
check('...all seven senders listed', until(lambda: len(fm.devices()) == 7), [x['id'] for x in fm.devices()])
L = fm.devices(); byk = {x['key']: x for x in L}
cam, ph, home = byk.get(K('70:c9:4e:11:22:33')), byk.get(K('7a:12:34:56:78:9a')), byk.get(K('10:20:30:40:50:60'))
hid, quiet, lap = byk.get(K('70:c9:4e:aa:bb:01')), byk.get(K('10:20:30:40:50:70')), byk.get(K('3c:22:fb:00:00:02'))
check('the same keys as Flock matches (a camera is one row on the radar)', cam and any(h['key'] == cam['key'] for h in fm.snapshot()['hits']))
check('access points: kind wifi with their name; clients: wifi-dev, no name', home['k'] == 'wifi' and home['n'] == 'MyHomeWiFi'
      and cam['k'] == 'wifi-dev' and cam['n'] == '' and lap['k'] == 'wifi-dev' and ph['k'] == 'wifi-dev', (home, cam, lap))
check('a hidden AP, and an AP heard only by its traffic: wifi, no name', hid['k'] == 'wifi' and hid['n'] == '' and quiet['k'] == 'wifi' and quiet['n'] == '')
check("a phone's random address: 'random address', no prefix; fixed addresses keep their prefix", ph['h'] == 'random address' and ph['p'] == ''
      and lap['p'] == '3c:22:fb' and cam['p'] == '70:c9:4e', (ph, lap['p']))
check('the network a phone asks for is nowhere', 'SecretHomeNet' not in json.dumps(L) and 'SecretHomeNet' not in json.dumps(fm.snapshot()))
check('no full address in the list (id = the last 4 hex digits, p = the maker prefix)', not any(':' in str(v) for x in L for kk, v in x.items() if kk != 'p')
      and ph['id'] == '789a', ph)
check('nearest first; signal and a rough distance', [x['m'] for x in L] == sorted(x['m'] for x in L) and ph['r'] == -40 and ph['m'] > 0)
pd = fm.detail(lap['key'])
check("a device's details: WI-FI DEVICE; heard, connected to, networks it asks for, signal, address, kept (job 358)", pd and pd['title'] == 'WI-FI DEVICE' and pd['k'] == 'wifi-dev'
      and [x[0] for x in pd['sections']] == ['Heard in monitor mode', 'Connected to', 'Networks it asks for', 'Signal', 'Address', 'Kept'], pd and [x[0] for x in pd['sections']])
sec = dict(pd['sections'])
check('...what it is, its address and prefix, nothing saved', dict(sec['Heard in monitor mode'])['What'].startswith('a device using')
      and dict(sec['Address'])['Address'] == '3c:22:fb:00:00:02' and dict(sec['Address'])['Prefix'].startswith('3c:22:fb')
      and 'Nothing saved' in dict(sec['Kept']), sec)
pd = fm.detail(home['key'])
check("an access point's details: WI-FI AP and its network name", pd['title'] == 'WI-FI AP' and pd['name'] == 'MyHomeWiFi'
      and dict(dict(pd['sections'])['Heard in monitor mode'])['Network name'] == 'MyHomeWiFi', pd['title'])
check('the camera: its Flock match details come first', fm.detail(K('70:c9:4e:11:22:33'))['title'] == 'FLOCK?')
check('a random address: no prefix row', 'Prefix' not in dict(dict(fm.detail(ph['key'])['sections'])['Address']))
check('the page line: "Monitor: on, ..."', any(n.startswith('Monitor: on') for n in notes), notes)
fm.set_all(False)
check('Monitor off, monitor mode still on: the list empties at once, the watch keeps running', fm.devices() == [] and fm.devs == {} and fm.running() and not fm.all)
fm.set_all(True)
check('...and on again (no restart)', fm.all and fm.running())
check('stop: monitor mode ends, the list goes with it', fm.stop() and until(lambda: fm.state == 'off' and not fm.running()) and fm.devs == {})

fw3 = H.FlockWatch({})
fw3.add_dev({'a': '3c:22:fb:00:00:09', 't': 'client', 'r': -50})
check('Monitor off: device lines are ignored', fw3.devs == {})
fw3.all = True
for bad in ({'a': 'zz', 't': 'client', 'r': -50}, {'a': '3c:22:fb:00:00:09', 't': 'printer', 'r': -50}, {'a': '3c:22:fb:00:00:09', 'r': -50}):
    fw3.add_dev(bad)
check('bad lines are ignored (address, kind)', fw3.devs == {}, fw3.devs)
fw3.add_dev({'a': '3C:22:FB:00:00:09', 't': 'device', 'r': True, 'ch': True})
fw3.add_dev({'a': '3c:22:fb:00:00:09', 't': 'client', 'r': -120, 'n': 'Leak'})
d9 = fw3.devs.get('3c:22:fb:00:00:09', {})
check('a bad signal or channel is not kept; a client keeps no name; "device" learns it is a client; lower case',
      'r' not in d9 and 'ch' not in d9 and d9.get('n') == '' and d9.get('t') == 'client' and d9.get('cnt') == 2, d9)
check('...a device with no signal yet is not listed', fw3.devices() == [])
fw3.add_dev({'a': '3c:22:fb:00:00:09', 't': 'client', 'r': -60, 'ch': 6})
fw3.add_dev({'a': '3c:22:fb:00:00:09', 't': 'client', 'r': -70, 'ch': 11})
d9 = fw3.devs['3c:22:fb:00:00:09']
check('signal smoothed, the latest channel', -70 < d9['r'] < -60 and d9['ch'] == 11, d9)
fw3.add_dev({'a': '0a:00:00:00:00:01', 't': 'ap', 'r': -50, 'n': 'X' * 40})
fw3.add_dev({'a': '0a:00:00:00:00:01', 't': 'client', 'r': -50})
check('an access point stays one, its name kept (32 characters at most)', fw3.devs['0a:00:00:00:00:01']['t'] == 'ap' and fw3.devs['0a:00:00:00:00:01']['n'] == 'X' * 32)
check('...an access point on a private address: no "random address" note, no prefix', [(x['h'], x['p']) for x in fw3.devices() if x['k'] == 'wifi'] == [('', '')])
fw3.devs['3c:22:fb:00:00:09']['last'] = time.time() - 61
check('a device not heard for 60 s leaves', all(x['key'] != K('3c:22:fb:00:00:09') for x in fw3.devices()) and '3c:22:fb:00:00:09' not in fw3.devs)
for i in range(305):
    fw3.add_dev({'a': '3c:22:fb:01:%02x:%02x' % (i // 256, i % 256), 't': 'client', 'r': -60 - (i % 30)})
check('at most 300 kept (the one heard longest ago makes room), 150 listed', len(fw3.devs) == 300 and len(fw3.devices()) == 150, (len(fw3.devs), len(fw3.devices())))

# the radar: Monitor and the probe watch share one monitor-mode helper
radar = H.Radar({})
radar.snapshot()                       # the page asks (else the radar's own watch stops monitor mode after 15 s)
radar.monitor = True
okk, msg = radar.wifimon_sync()
check('Monitor wanted: monitor mode starts with every device', okk and radar.flock.running() and radar.flock.all, msg)
check('...its devices in the snapshot (R.mon)', until(lambda: len(radar.snapshot()['mon']['devs']) == 7), radar.snapshot()['mon'])
R = radar.snapshot()
check('R.mon: on, state, rate and hop; the probe watch not asked for', R['mon']['on'] is True and R['mon']['state'] == 'on' and 'rate' in R['mon']
      and 'hop' in R['mon'] and R['flock']['probe_on'] is False, {k: v for k, v in R['mon'].items() if k != 'devs'})
check('who has the Wi-Fi (for refusals): Monitor', radar.mon_who() == 'Monitor')
pid = radar.flock.proc.pid
radar.flock_probe = True
okk, msg = radar.wifimon_sync()
check('the probe watch as well: the same helper, no restart', okk and radar.flock.running() and radar.flock.proc.pid == pid and radar.flock.all)
check('...both: "monitor mode (Monitor and the Flock probe watch)"', radar.mon_who() == 'monitor mode (Monitor and the Flock probe watch)')
radar.monitor = False
okk, msg = radar.wifimon_sync()
R = radar.snapshot()
check('Monitor off, the probe watch on: monitor mode stays, the device list goes', okk and radar.flock.running() and radar.flock.proc.pid == pid
      and not radar.flock.all and R['mon']['devs'] == [] and R['mon']['on'] is False and R['flock']['probe_on'] is True)
check('...who has the Wi-Fi: the Flock probe watch (the old wording)', radar.mon_who() == 'the Flock probe watch')
radar.flock_probe = False
okk, msg = radar.wifimon_sync()
check('neither wanted: monitor mode stops', okk and 'stopping' in msg and until(lambda: not radar.flock.running()), msg)
R = radar.snapshot()
check('...both off in the snapshot', R['mon']['on'] is False and R['flock']['probe_on'] is False and R['mon']['state'] == 'off')
radar.monitor = True
radar.wifimon_sync()
until(lambda: radar.flock.state == 'on')
for kid in subprocess.run(['pgrep', '-P', str(radar.flock.proc.pid)], capture_output=True, text=True).stdout.split():
    os.kill(int(kid), 9)               # the helper itself ends (under sudo), as on a time limit
check('monitor mode ending by itself (time limit, refused) turns Monitor off too', until(lambda: radar.snapshot()['mon']['on'] is False and not radar.monitor))
radar.monitor = radar.flock_probe = True
radar.wifimon_sync()
radar.stop()
check('the radar stops: monitor mode stops, neither is wanted any more', not radar.monitor and not radar.flock_probe and until(lambda: not radar.flock.running()))
radar.flock.stop()
radar2 = H.Radar({})
radar2.snapshot()
t2 = time.time()
radar2.devs = {'10:20:30:40:50:60': {'k': 'wifi', 'first': t2, 'last': t2, 'r': -52, 'n': 'MyHomeWiFi'},
               '0a:aa:bb:cc:dd:ee': {'k': 'wifi', 'first': t2, 'last': t2, 'r': -60, 'n': 'TestNet'}}
radar2.monitor = True
radar2.flock.all, radar2.flock.state = True, 'on'
radar2.flock.proc = subprocess.Popen(['sleep', '30'])              # stands in for a running helper
radar2.flock.add_dev({'a': '10:20:30:40:50:60', 't': 'ap', 'r': -50, 'n': 'MyHomeWiFi'})
R = radar2.snapshot()
check("an access point the radar's own scan had: listed once, by Monitor (its fresher entry)", [e['n'] for e in R['devs']] == ['TestNet']
      and [e['n'] for e in R['mon']['devs']] == ['MyHomeWiFi'], ([e['n'] for e in R['devs']], [e['n'] for e in R['mon']['devs']]))
radar2.monitor = False
R = radar2.snapshot()
check('...Monitor off: the scan entry is back', sorted(e['n'] for e in R['devs']) == ['MyHomeWiFi', 'TestNet'] and R['mon']['devs'] == [])
radar2.flock.proc.kill(); radar2.flock.proc.wait()
print('ALL PASS' if ok else 'SOME FAILED'); sys.exit(0 if ok else 1)
