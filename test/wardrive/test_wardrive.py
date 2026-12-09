# SPDX-License-Identifier: GPL-3.0-or-later
"""wardrive off the kit: the format against what WiGLE published, the channel maths against the published
channel plans, and the survey's own behaviour - including what it does with no fix, which is the case that
decides whether this file is worth having.

Every device and every fix here is made up. Nothing in this test reads a real network or a real position.
"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import csv
import io
import os
import sys
import tempfile
import time

sys.path.insert(0, (REPO + '/share'))
import wardrive as W                                                     # noqa: E402

ok, n = True, 0


def check(name, cond, info=''):
    global ok, n
    n += 1
    ok = ok and bool(cond)
    print(('ok   ' if cond else 'FAIL ') + name + (' | ' + str(info) if info != '' else ''))


# ------------------------------------------------------------------ the format, against the published spec
# api.wigle.net/csvFormat.html, read 1 December 2026: fourteen fixed columns in this order.
PUBLISHED = ['MAC', 'SSID', 'AuthMode', 'FirstSeen', 'Channel', 'Frequency', 'RSSI', 'CurrentLatitude',
             'CurrentLongitude', 'AltitudeMeters', 'AccuracyMeters', 'RCOIs', 'MfgrId', 'Type']
check('the fourteen columns are the published ones, in order', list(W.COLUMNS) == PUBLISHED, len(W.COLUMNS))
check('the version is the current published one', W.FORMAT == 'WigleWifi-1.6', W.FORMAT)
ph = W.preheader({'app': 'Spectral 1.0', 'model': 'uConsole CM4', 'release': '6.12.0', 'board': 'cm4'})
check('the metadata line names the format first', ph.startswith('WigleWifi-1.6,'), ph[:30])
for key in ('appRelease', 'model', 'release', 'device', 'display', 'board', 'brand', 'star', 'body', 'subBody'):
    check('...and carries %s' % key, '%s=' % key in ph)
check('...star is Sol and the body is Earth', 'star=Sol,body=3,subBody=0' in ph, ph[-30:])
check('...and it is one line with no stray comma in a value',
      len(ph.splitlines()) == 1 and ph.count('=') == 10, ph.count('='))

# FirstSeen: "YYYY-MM-DD hh:mm:ss", UTC assumed (quoted from that page).
t = 1764633600.0                                   # a fixed instant, so this test cannot drift with the clock
check('FirstSeen is the published pattern', W.stamp(t) == time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime(t)),
      W.stamp(t))
check('...and it is UTC, not local', W.stamp(t) != time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(t))
      or time.timezone == 0, (W.stamp(t), time.tzname))
check('...with seconds precision and no offset', len(W.stamp(t)) == 19 and '+' not in W.stamp(t), W.stamp(t))

# ------------------------------------------------------------------------- channels, against the band plans
for mhz, ch, band in ((2412, 1, '2.4'), (2437, 6, '2.4'), (2472, 13, '2.4'), (2484, 14, '2.4'),
                      (5160, 32, '5'), (5180, 36, '5'), (5500, 100, '5'), (5825, 165, '5'), (5885, 177, '5'),
                      (5955, 1, '6'), (6195, 49, '6'), (7115, 233, '6')):
    check('%d MHz is channel %-3d (%s GHz)' % (mhz, ch, band),
          W.channel_of(mhz) == ch and W.band_of(mhz) == band, (W.channel_of(mhz), W.band_of(mhz)))
for mhz in (0, 2400, 2473, 5890, 7200, 433920, None, 'x'):
    check('%-8s is not a channel' % mhz, W.channel_of(mhz) is None, W.channel_of(mhz))

# --------------------------------------------------------------------------------------- the AuthMode column
RSN_PSK = {'sec': {'RSN': {'Pairwise ciphers': 'CCMP', 'Authentication suites': 'PSK'}}, 'cap': 'ESS Privacy'}
RSN_EAP = {'sec': {'RSN': {'Pairwise ciphers': 'CCMP', 'Authentication suites': 'IEEE 802.1X'}}, 'cap': 'ESS Privacy'}
RSN_SAE = {'sec': {'RSN': {'Pairwise ciphers': 'CCMP', 'Authentication suites': 'SAE'}}, 'cap': 'ESS Privacy'}
RSN_OWE = {'sec': {'RSN': {'Pairwise ciphers': 'CCMP', 'Authentication suites': 'OWE'}}, 'cap': 'ESS Privacy'}
MIXED = {'sec': {'RSN': {'Pairwise ciphers': 'CCMP TKIP', 'Authentication suites': 'PSK'},
                 'WPA': {'Pairwise ciphers': 'TKIP', 'Authentication suites': 'PSK'}}, 'cap': 'ESS Privacy'}
WEP = {'cap': 'ESS Privacy ShortSlotTime (0x1511)'}
OPEN = {'cap': 'ESS ShortSlotTime (0x0421)'}
# The published example is [WPA2-EAP-CCMP][ESS], so that case is the one that must come out exactly.
check('the published example comes out exactly', W.auth_mode(RSN_EAP) == '[WPA2-EAP-CCMP][ESS]',
      W.auth_mode(RSN_EAP))
check('WPA2 personal', W.auth_mode(RSN_PSK) == '[WPA2-PSK-CCMP][ESS]', W.auth_mode(RSN_PSK))
check('WPA3 is SAE, not WPA2', W.auth_mode(RSN_SAE) == '[WPA3-SAE-CCMP][ESS]', W.auth_mode(RSN_SAE))
check('open-but-encrypted (OWE) is WPA3 too', W.auth_mode(RSN_OWE) == '[WPA3-OWE-CCMP][ESS]', W.auth_mode(RSN_OWE))
check('a WPA/WPA2 mixed beacon gives both, WPA first',
      W.auth_mode(MIXED) == '[WPA-PSK-TKIP][WPA2-PSK-CCMP+TKIP][ESS]', W.auth_mode(MIXED))
check('privacy with no RSN and no WPA is WEP', W.auth_mode(WEP) == '[WEP][ESS]', W.auth_mode(WEP))
check('an open network is [ESS] alone', W.auth_mode(OPEN) == '[ESS]', W.auth_mode(OPEN))
check('an ad-hoc network is [IBSS]', W.auth_mode({'cap': 'IBSS'}) == '[IBSS]', W.auth_mode({'cap': 'IBSS'}))
check('WPS is marked, before [ESS]',
      W.auth_mode(dict(RSN_PSK, wps={'maker': 'x'})) == '[WPA2-PSK-CCMP][WPS][ESS]',
      W.auth_mode(dict(RSN_PSK, wps={'maker': 'x'})))
check('nothing parsed at all still gives a valid token', W.auth_mode({}) == '[ESS]', W.auth_mode({}))
check('a Bluetooth row keeps the published shape', W.ble_auth('ble') == 'Misc [LE]', W.ble_auth('ble'))
check('...and names the kind when the listener knew it', W.ble_auth('find-my') == 'Find My [LE]',
      W.ble_auth('find-my'))

# ------------------------------------------------------------------------------------------------ distance
check('a degree of latitude is about 111 km', 110500 < W.metres(0, 0, 1, 0) < 111500, round(W.metres(0, 0, 1, 0)))
check('and it is symmetric', abs(W.metres(39.74, -104.99, 39.84, -105.09) - W.metres(39.84, -105.09, 39.74, -104.99)) < 1e-6)
check('zero distance is zero', W.metres(39.74, -104.99, 39.74, -104.99) == 0)

# ----------------------------------------------------------------------------------------------- the fix
check('no fix at all', W.fix_of(None) is None)
check('mode 1 is not a fix', W.fix_of({'mode': 1, 'lat': 1, 'lon': 2}) is None)
check('mode 2 with no position is not a fix', W.fix_of({'mode': 2}) is None)
f2 = W.fix_of({'mode': 2, 'lat': 39.74, 'lon': -104.99, 'alt': 12.0, 'eph': 8.3, 'sats': 7})
check('a 2D fix places a device but has no altitude', f2 and f2['alt'] is None and f2['lat'] == 39.74, f2)
f3 = W.fix_of({'mode': 3, 'lat': 39.74, 'lon': -104.99, 'alt': 12.0, 'eph': 8.3, 'sats': 10})
check('a 3D fix carries altitude and the error estimate', f3 and f3['alt'] == 12.0 and f3['acc'] == 8.3, f3)

# -------------------------------------------------------------------------------------------- the survey
AP = {'k': 'wifi', 'a': 'aa:bb:cc:dd:ee:01', 'n': 'Lab, "guest"', 'r': -62, 'f': 2437, 'x': RSN_PSK}
AP2 = {'k': 'wifi', 'a': 'aa:bb:cc:dd:ee:02', 'n': 'Open Hotspot', 'r': -70, 'f': 5180, 'x': OPEN}
TAG = {'k': 'ble', 'a': 'd1:d2:d3:d4:d5:d6', 'n': '', 'r': -80, 't': 'find-my', 'at': 1}
GPS = {'mode': 3, 'lat': 39.740000, 'lon': -104.990000, 'alt': 10.0, 'eph': 5.0, 'sats': 9}


def gps_at(lat, lon):
    return dict(GPS, lat=lat, lon=lon)


d = tempfile.mkdtemp(prefix='wd-')
p = os.path.join(d, 'survey.csv')
T0 = 1764633600.0            # a fixed instant, so the rows do not drift with the clock
s = W.Survey(p, {'app': 'Spectral'}, now=T0)

# ...with no fix: counted, but nothing written down
check('heard with no fix: nothing written', s.heard(AP, now=T0 + 1) is False)
check('...the device is still counted', len(s.devs) == 1 and s.counts()['wifi'] == 1, s.counts())
check('...and no file was created at all', not os.path.exists(p))
check('...and the screen says why', 'no GPS fix' in s.words(), s.words())

# ...then a fix arrives
check('a fix is taken', s.gps(GPS, now=T0 + 2) is True)
check('...and starts the track', len(s.track) == 1, s.track)
check('a row is written on the next sighting', s.heard(AP, now=T0 + 3) is True)
check('...and the file exists now', os.path.exists(p))
check('standing still writes no second row', s.heard(AP, now=T0 + 4) is False, s.log.rows)
check('...nor does a slightly stronger signal', s.heard(dict(AP, r=-59), now=T0 + 5) is False, s.log.rows)
check('a much stronger signal does', s.heard(dict(AP, r=-45), now=T0 + 6) is True, s.log.rows)

# ...moving on
s.gps(gps_at(39.740000, -104.989000), now=T0 + 10)                # about 86 m east
check('moving writes another row for the same device', s.heard(AP, now=T0 + 11) is True, s.log.rows)
check('...and the track grew', len(s.track) == 2, s.track)
s.gps(gps_at(39.740010, -104.989000), now=T0 + 12)                # about 1 m: not a new track point
check('a metre does not make a track point', len(s.track) == 2, len(s.track))

# ...other devices
check('a second network is placed', s.heard(AP2, now=T0 + 13) is True)
check('a Bluetooth device is placed too', s.heard(TAG, now=T0 + 14) is True)
c = s.counts()
check('the counts add up', (c['wifi'], c['ble'], c['open'], c['wpa'], c['placed']) == (2, 1, 1, 1, 3), c)
check('...and the open one is called open', s.security(s.devs[AP2['a']]) == 'open')
check('...and the secured one is not', s.security(s.devs[AP['a']]) == 'wpa')

snap = s.snapshot(now=T0 + 15)
check('the snapshot names the file and the rows', snap['file'] == 'survey.csv' and snap['rows'] == s.log.rows,
      (snap['file'], snap['rows']))
check('...and no full address leaves the kit',
      all(len(e['id']) == 4 and ':' not in e['id'] for e in snap['devs']), [e['id'] for e in snap['devs']])
check('...the strongest placed device is first', snap['devs'][0]['n'] == 'Lab, "guest"', snap['devs'][0])
check('...every placed device has a position', all(e['lat'] is not None for e in snap['devs']), snap['devs'])
check('...the track is in it', len(snap['track']) == 2 and len(snap['track'][0]) == 3, snap['track'])
check('...and the band and channel are there',
      [e['band'] for e in snap['devs'] if e['k'] == 'wifi'] and
      {(e['ch'], e['band']) for e in snap['devs'] if e['k'] == 'wifi'} == {(6, '2.4'), (36, '5')},
      [(e['ch'], e['band']) for e in snap['devs']])
s.close()

# ------------------------------------------------------- read the file back the way another tool would
raw = open(p, encoding='utf-8', newline='').read()
lines = raw.splitlines()
check('line 1 is the metadata line', lines[0].startswith('WigleWifi-1.6,'), lines[0][:24])
check('line 2 is the column header', lines[1] == ','.join(PUBLISHED), lines[1][:40])
rows = list(csv.DictReader(io.StringIO('\n'.join(lines[1:]))))
check('every row parses with the published fieldnames', len(rows) == s.log.rows, (len(rows), s.log.rows))
check('...and each has all fourteen fields', all(len(r) == 14 and None not in r.values() for r in rows))
check('the name with a comma and a quote survived the round trip',
      any(r['SSID'] == 'Lab, "guest"' for r in rows), [r['SSID'] for r in rows])
w = [r for r in rows if r['Type'] == 'WIFI']
b = [r for r in rows if r['Type'] == 'BLE']
check('the Wi-Fi rows are typed WIFI and the Bluetooth ones BLE', len(w) == 4 and len(b) == 1, (len(w), len(b)))
check('a Bluetooth row has channel 0 and no frequency, as published',
      b[0]['Channel'] == '0' and b[0]['Frequency'] == '', (b[0]['Channel'], b[0]['Frequency']))
check('...and its AuthMode keeps the published shape', b[0]['AuthMode'] == 'Find My [LE]', b[0]['AuthMode'])
check('a Wi-Fi row carries its channel AND its frequency',
      any(r['Channel'] == '6' and r['Frequency'] == '2437' for r in w), [(r['Channel'], r['Frequency']) for r in w])
check('every MAC is upper case with colons',
      all(r['MAC'] == r['MAC'].upper() and r['MAC'].count(':') == 5 for r in rows), [r['MAC'] for r in rows])
check('every row has a position', all(r['CurrentLatitude'] and r['CurrentLongitude'] for r in rows))
check('...to six decimal places', all(len(r['CurrentLatitude'].split('.')[1]) == 6 for r in rows))
check('the 3D fix put altitude and accuracy in', all(r['AltitudeMeters'] and r['AccuracyMeters'] for r in rows))
check('RCOIs and MfgrId are empty rather than invented',
      all(r['RCOIs'] == '' and r['MfgrId'] == '' for r in rows))
check('every RSSI is a negative integer', all(int(r['RSSI']) < 0 for r in rows), [r['RSSI'] for r in rows])
check('every FirstSeen parses as the published pattern',
      all(time.strptime(r['FirstSeen'], '%Y-%m-%d %H:%M:%S') for r in rows), rows[0]['FirstSeen'])

# ---------------------------------------------------------------------- appending to an existing file
s2 = W.Survey(p, {'app': 'Spectral'}, now=T0 + 100)
s2.gps(GPS, now=T0 + 101)
s2.heard(AP, now=T0 + 102)
s2.close()
again = open(p, encoding='utf-8').read().splitlines()
check('a second survey appends and does not write the header twice',
      again.count(','.join(PUBLISHED)) == 1 and len(again) == len(lines) + 1, (len(lines), len(again)))

# ------------------------------------------------------------------------------- the rails and refusals
s3 = W.Survey(os.path.join(d, 'b.csv'), now=T0 + 200)
s3.gps(GPS, now=T0 + 201)
W.MAX_DEVS, keep = 2, W.MAX_DEVS
for i in range(4):
    s3.heard({'k': 'wifi', 'a': '02:00:00:00:00:%02d' % i, 'n': '', 'r': -70, 'f': 2412, 'x': OPEN}, now=T0 + 202)
check('the device table has a hard stop', len(s3.devs) == 2 and s3.full is True, (len(s3.devs), s3.full))
W.MAX_DEVS = keep
check('a line with no address is ignored', s3.heard({'k': 'wifi', 'r': -70}, now=T0 + 203) is False)
check('a line with no signal is ignored', s3.heard({'k': 'wifi', 'a': 'aa:aa:aa:aa:aa:aa'}, now=T0 + 203) is False)
s4 = W.Survey(os.path.join(d, 'c.csv'), now=T0 + 300)
s4.gps(GPS, now=T0 + 300)
check('a stale fix does not place anything', s4.heard(AP, now=T0 + 400) is False)
check('...and it is counted as a no-fix sighting', s4.nofix_n == 1, s4.nofix_n)
s4.close()

# Nothing in this module reaches the network. Checked against the CODE, not the prose: the docstring says the
# word "uploaded" on purpose, and a check that cannot tell those apart is a check that will be deleted later.
src = open((REPO + '/share/wardrive.py'), encoding='utf-8').read()
code = '\n'.join(l.split('#')[0] for l in src.split('\"\"\"', 2)[2].splitlines())
NET = ('urllib', 'requests', 'socket', 'http.client', 'httpx', 'wigle.net', 'curl', 'post(')
check('nothing in the code reaches the network', not any(x in code for x in NET),
      [x for x in NET if x in code])
# ...and over the CODE again, not the source: the docstring has a line of prose beginning "from Android",
# which a line-based scan of the whole file reads as an import. That is the same mistake twice in one check.
imports = [l for l in code.splitlines() if l.startswith(('import ', 'from '))]
check('...and it imports nothing that could',
      all(l.split()[1].split('.')[0] in ('csv', 'io', 'math', 'os', 'sys', 'time', 'digiconf') for l in imports), imports)
# (digiconf: where the install is and whose home the log goes to; it reads one settings file, nothing else)
check('...and it says so', 'Nothing is uploaded' in src)
check('it says nothing here transmits', 'NOTHING HERE TRANSMITS' in src)
check('it credits the published format and names what is ours',
      'api.wigle.net/csvFormat.html' in src and 'does NOT settle' in src)

print('\n%d checks, %s' % (n, 'ALL PASS' if ok else 'SOMETHING FAILED'))
sys.exit(0 if ok else 1)
