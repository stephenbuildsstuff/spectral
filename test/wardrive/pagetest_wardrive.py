# SPDX-License-Identifier: GPL-3.0-or-later
"""The survey through the kit's own page server and screen, with a stub listener on a made-up street and a stub
GPS that walks. Run test/wardrive/setup_wd.sh first (it installs both stubs and starts the page server).

Nothing here touches a real network or a real position: every address, name and coordinate comes from the stubs.
"""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import csv
import glob
import json
import os
import re
import subprocess
import sys
import time

from playwright.sync_api import sync_playwright

sys.path.insert(0, (REPO + '/share'))
import wardrive as W                                                      # noqa: E402

WDIR = '/home/kali/Recordings/Wardrive'
ok = True


def check(n, c, i=''):
    global ok
    ok = ok and bool(c)
    print(('PASS ' if c else 'FAIL ') + n + (' | ' + str(i) if i != '' else ''))


page = subprocess.run(['curl', '-s', '--noproxy', '127.0.0.1', 'http://127.0.0.1:8090/'],
                      capture_output=True, text=True).stdout
TOKEN = re.search(r"['\"]([0-9a-f]{32})['\"]", page).group(1)


def post(obj):
    out = subprocess.run(['curl', '-s', '--noproxy', '127.0.0.1', '-X', 'POST',
                          '-H', 'Content-Type: application/json', '-H', 'X-Digi-Token: ' + TOKEN,
                          '-d', json.dumps(obj), 'http://127.0.0.1:8090/api/do'],
                         capture_output=True, text=True).stdout
    try:
        return json.loads(out)
    except ValueError:
        return {'raw': out[:200]}


def state(q=''):
    return json.loads(subprocess.run(['curl', '-s', '--noproxy', '127.0.0.1',
                                      'http://127.0.0.1:8090/api/state?' + q],
                                     capture_output=True, text=True).stdout)


# ------------------------------------------------------------------------------------- off, and the GPS is there
s0 = state('wd=1')
check('the kit offers the survey, idle', (s0.get('wd') or {}).get('on') is False, s0.get('wd'))
check('...and says it is installed', (s0.get('wd') or {}).get('ok') is True)
g = (s0.get('wardrive') or {}).get('fix')
check('the GPS has a fix before the survey starts', g and g['mode'] >= 2 and g['lat'] is not None, g)
check('...with an error estimate, which the log has a column for', g and g.get('acc') is not None, g)
check('nothing has been written yet', not os.path.isdir(WDIR) or not os.listdir(WDIR))

# ----------------------------------------------------------------------------------------------------- it runs
r = post({'a': 'wardrive', 'cmd': 'on'})
check('the survey starts', r.get('ok') is True, r.get('msg'))
check('...and says it is writing things down', 'writing down' in (r.get('msg') or ''), r.get('msg'))
check('starting it twice is not an error', post({'a': 'wardrive', 'cmd': 'on'}).get('ok') is True)
check('a bad command is refused', post({'a': 'wardrive', 'cmd': 'sideways'}).get('ok') is False)

d = {}
for _ in range(60):
    d = state('wd=1').get('wardrive') or {}
    if (d.get('counts') or {}).get('placed', 0) >= 10 and len(d.get('track') or []) >= 3:
        break
    time.sleep(1)
c = d.get('counts') or {}
check('it hears the whole street', c.get('wifi') == 7 and c.get('ble') == 3, c)
check('...and places every one of them', c.get('placed') == 10, c.get('placed'))
check('...spelling each security case', (c.get('open'), c.get('wep'), c.get('wpa'), c.get('wpa3')) == (1, 1, 4, 1), c)
check('the track grew as the kit walked', len(d.get('track') or []) >= 3, len(d.get('track') or []))
check('...and each point is lat, lon and a time',
      all(len(p) == 3 for p in d['track']) and d['track'][0][0] != d['track'][-1][0] or
      d['track'][0][1] != d['track'][-1][1], d['track'][:2])
check('rows were written', (d.get('rows') or 0) >= 10, d.get('rows'))
check('...to a named file with bytes in it', d.get('file', '').startswith('wardrive-') and d.get('bytes', 0) > 0,
      (d.get('file'), d.get('bytes')))
check('nothing errored', not d.get('err') and not d.get('full'), (d.get('err'), d.get('full')))
check('the listener is the radar-s own', d.get('listening') is True and 'test stub' in (d.get('info') or ''),
      d.get('info'))
dev = {e['n']: e for e in d.get('devs') or [] if e.get('n')}
check('every device carries its channel and band',
      dev['LAB-CORP']['ch'] == 6 and dev['LAB-CORP']['band'] == '2.4', dev.get('LAB-CORP'))
check('...the 5 GHz one too', dev['LAB-STAFF']['ch'] == 36 and dev['LAB-STAFF']['band'] == '5', dev.get('LAB-STAFF'))
check('...and the 6 GHz one, whose channel number also exists on 5 GHz',
      dev['LAB-GUEST-6G']['ch'] == 1 and dev['LAB-GUEST-6G']['band'] == '6', dev.get('LAB-GUEST-6G'))
check('...and its maker, from the address prefix', dev['LAB-CORP'].get('mk') == 'NETGEAR', dev['LAB-CORP'].get('mk'))
check('a Bluetooth device on a random address is named as one',
      any(e.get('mk') == 'private address' for e in d['devs'] if e['k'] == 'ble'),
      [(e['id'], e.get('mk')) for e in d['devs'] if e['k'] == 'ble'])
check('no full address is in what the page is given',
      all(len(e['id']) == 4 and len(e['p']) == 8 for e in d['devs']), [e['id'] for e in d['devs']][:4])

# the radar still works: the survey feeds off its reader thread, and an exception there once killed it
rd = state('radar=1&wd=1').get('radar') or {}
check('the radar is still alive while the survey runs', rd.get('on') is True and len(rd.get('devs') or []) >= 8,
      len(rd.get('devs') or []))

# ------------------------------------------------------------------------------------- the file another tool reads
files = sorted(glob.glob(os.path.join(WDIR, '*.csv')))
check('exactly one log was written', len(files) == 1, files)
raw = open(files[0], encoding='utf-8', newline='').read()
lines = raw.splitlines()
check('its first line is the metadata line, with this kit-s own values',
      lines[0].startswith('WigleWifi-1.6,') and 'brand=ClockworkPi' in lines[0] and 'star=Sol,body=3,subBody=0' in lines[0],
      lines[0][:70])
check('...and the kernel it is running, not a made-up one', re.search(r'release=\d+\.\d+', lines[0]) is not None,
      lines[0])
check('its second line is the published column header', lines[1] == ','.join(W.COLUMNS), lines[1][:50])
rows = list(csv.DictReader(lines[1:]))
check('every row parses', len(rows) == d['rows'] or len(rows) >= 10, (len(rows), d['rows']))
check('...with all fourteen fields each', all(len(r) == 14 and None not in r.values() for r in rows))
by = {}
for r in rows:
    by.setdefault(r['SSID'], []).append(r)
check('the WPA2 personal network reads as one', by['LAB-CORP'][0]['AuthMode'] == '[WPA2-PSK-CCMP][WPS][ESS]',
      by['LAB-CORP'][0]['AuthMode'])
check('the enterprise one is EAP, which is the published example-s own shape',
      by['LAB-STAFF'][0]['AuthMode'] == '[WPA2-EAP-CCMP][ESS]', by['LAB-STAFF'][0]['AuthMode'])
check('the WPA3 one is SAE', by['LAB-GUEST-6G'][0]['AuthMode'] == '[WPA3-SAE-CCMP][ESS]',
      by['LAB-GUEST-6G'][0]['AuthMode'])
check('the mixed beacon carries both', by['UnitNextDoor'][0]['AuthMode'] == '[WPA-PSK-TKIP][WPA2-PSK-CCMP+TKIP][ESS]',
      by['UnitNextDoor'][0]['AuthMode'])
check('the old printer is WEP', by['OldPrinter'][0]['AuthMode'] == '[WEP][ESS]', by['OldPrinter'][0]['AuthMode'])
check('the car park hotspot is open', by['CarPark Free WiFi'][0]['AuthMode'] == '[ESS]',
      by['CarPark Free WiFi'][0]['AuthMode'])
check('the hidden network has an empty name and is still written down',
      any(r['SSID'] == '' and r['Type'] == 'WIFI' for r in rows))
check('the Bluetooth rows keep the published shape',
      all(r['Channel'] == '0' and r['Frequency'] == '' and r['AuthMode'].endswith('[LE]')
          for r in rows if r['Type'] == 'BLE'),
      [(r['AuthMode'], r['Channel'], r['Frequency']) for r in rows if r['Type'] == 'BLE'][:3])
check('the 6 GHz row carries its frequency, which is the only thing telling it from channel 1 on 2.4 GHz',
      by['LAB-GUEST-6G'][0]['Frequency'] == '5955' and by['LAB-GUEST-6G'][0]['Channel'] == '1',
      (by['LAB-GUEST-6G'][0]['Channel'], by['LAB-GUEST-6G'][0]['Frequency']))
check('every row has a position and an altitude', all(r['CurrentLatitude'] and r['AltitudeMeters'] for r in rows))
check('...and the accuracy the GPS reported', all(r['AccuracyMeters'] == '6.4' for r in rows),
      {r['AccuracyMeters'] for r in rows})
check('every timestamp is the published pattern, in UTC',
      all(time.strptime(r['FirstSeen'], '%Y-%m-%d %H:%M:%S') for r in rows))
check('...and is within a few minutes of now, so it is not local time read as UTC',
      abs(time.mktime(time.strptime(rows[0]['FirstSeen'], '%Y-%m-%d %H:%M:%S')) - time.mktime(time.gmtime()))
      < 300, rows[0]['FirstSeen'])
check('one device has several rows, because the kit moved',
      max(len(v) for v in by.values()) > 1, {k: len(v) for k, v in by.items()})
check('...and they are at different places',
      any(len({r['CurrentLongitude'] for r in v}) > 1 for v in by.values() if len(v) > 1))

# ------------------------------------------------------------- against an implementation we did not write
kis = '/usr/bin/kismetdb_to_wiglecsv'
if os.path.exists(kis):
    out = subprocess.run(['strings', kis], capture_output=True, text=True).stdout
    hdr = next((l for l in out.splitlines() if l.startswith('MAC,SSID,AuthMode,')), '')
    pre = next((l for l in out.splitlines() if l.startswith('WigleWifi-1.')), '')
    theirs = hdr.split(',')
    check('Kismet-s own columns are ours with the 1.6 additions left out',
          theirs and [c for c in W.COLUMNS if c in theirs] == theirs, (len(theirs), theirs[:4]))
    check('...and the three we add are exactly what 1.6 added',
          set(W.COLUMNS) - set(theirs) == {'Frequency', 'RCOIs', 'MfgrId'}, set(W.COLUMNS) - set(theirs))
    mine = [k.split('=')[0] for k in W.preheader().split(',')[1:]]
    check('...its metadata keys are in our order',
          [k for k in mine if k in pre] == [k.split('=')[0] for k in pre.split(',')[1:] if k.split('=')[0] in mine],
          pre[:60])
    check('...it uses the same timestamp pattern', '%Y-%m-%d %H:%M:%S' in out)
    for tok in ('[WPA3-', '[WPA2-', '[WPA-', '[WEP]', '[WPS]', '[ESS]', 'WIFI'):
        check('...and the same token %-8s' % tok, tok in out)
else:
    print('NOTE: kismetdb_to_wiglecsv is not on this box, so the independent check did not run')

# --------------------------------------------------------------------------------------- the screen itself
with sync_playwright() as pw:
    br = pw.chromium.launch()
    pg = br.new_page(viewport={'width': 1280, 'height': 480})
    pg.goto('http://127.0.0.1:8090/', wait_until='networkidle')
    pg.wait_for_timeout(1500)
    pg.evaluate("() => show('wifi')")
    pg.wait_for_timeout(600)
    row = pg.evaluate("""() => { const r = document.getElementById('wr-wardrive');
        return {there: !!r, shown: r && r.offsetParent !== null, k: r && r.querySelector('.k').textContent,
                v: r && r.querySelector('.v').textContent, hot: r && r.querySelector('.v').classList.contains('hot')}; }""")
    check('the Wi-Fi screen has the survey row', row['there'] and row['shown'], row)
    check('...and it says the survey is running, with how many are placed',
          row['hot'] and 'placed' in (row['v'] or ''), row['v'])
    pg.evaluate("() => show('wardrive')")
    pg.wait_for_timeout(2500)
    v = pg.evaluate("""() => ({start: getComputedStyle(document.getElementById('wd-start')).display,
        run: getComputedStyle(document.getElementById('wd-run')).display,
        one: document.getElementById('wd-1').textContent, two: document.getElementById('wd-2').textContent,
        head: document.getElementById('wd-head').textContent,
        items: document.querySelectorAll('#wd-items .item').length,
        legend: document.querySelectorAll('#wd-key span').length,
        rows: [...document.querySelectorAll('#wd-items .item')].slice(0, 3).map(e => e.textContent)})""")
    check('the running screen is showing, not the start screen', v['start'] == 'none' and v['run'] == 'flex', v)
    check('the top line says it is surveying, with the counts',
          'SURVEY' in v['one'] and 'network' in v['one'] and 'Bluetooth' in v['one'], v['one'])
    check('...and the second line names the file and the rows',
          'placed' in v['two'] and 'rows in wardrive-' in v['two'], v['two'])
    check('every device is a row on screen', v['items'] == 10, v['items'])
    check('...naming the network, its maker and its channel',
          any('LAB-CORP' in t and 'NETGEAR' in t and 'ch 6' in t for t in v['rows']), v['rows'])
    check('the colour legend is drawn once', v['legend'] == 5, v['legend'])
    mp = pg.evaluate("""() => { const m = maps.wardrive;
        if (!m) return {no: true};
        return {n: m.layers.size, track: !!m.wdTrack, me: !!m.wdMe,
                tiles: document.querySelectorAll('#m-wardrive img.leaflet-tile').length,
                box: [document.getElementById('m-wardrive').clientWidth, document.getElementById('m-wardrive').clientHeight]}; }""")
    check('the map has a marker for every placed device, plus the track and the kit',
          mp.get('n') == 10 and mp.get('track') and mp.get('me'), mp)
    check('...and it has a size, so Leaflet laid the tiles out for the real box',
          mp.get('box', [0, 0])[0] > 400 and mp.get('box', [0, 0])[1] > 200, mp.get('box'))
    # nothing scrolls off on the kit's screen
    # Two things are outside their box on purpose: Leaflet positions its panes beyond the map and clips them
    # with overflow:hidden, and the device list scrolls - a row below the fold is reachable, not lost. So this
    # asks about every OTHER element, and then that the list's own box fits and does scroll.
    off = pg.evaluate("""() => [...document.querySelectorAll('#v-wardrive *')].filter(e => {
        if (e.closest('#m-wardrive') || e.closest('#wd-items')) return false;
        const r = e.getBoundingClientRect();
        return r.width > 0 && (r.right > innerWidth + 1 || r.bottom > innerHeight + 1); })
        .map(e => e.tagName + '#' + (e.id || '') + '.' + (e.getAttribute('class') || ''))""")
    check('nothing runs off the kit-s screen', not off, off[:4])
    box = pg.evaluate("""() => { const e = document.getElementById('wd-items'), r = e.getBoundingClientRect();
        return {fits: r.bottom <= innerHeight + 1 && r.right <= innerWidth + 1, h: Math.round(r.height),
                scrolls: e.scrollHeight > e.clientHeight, canScroll: getComputedStyle(e).overflowY}; }""")
    check('...the device list fits on the screen and scrolls for the rest',
          box['fits'] and box['canScroll'] in ('auto', 'scroll'), box)
    last = pg.evaluate("""() => { const e = document.getElementById('wd-items');
        e.scrollTop = e.scrollHeight;
        const it = e.querySelector('.item:last-child').getBoundingClientRect();
        return {bottom: Math.round(it.bottom), h: innerHeight, inside: it.bottom <= innerHeight + 1}; }""")
    check('...and scrolled to the end, the last device is on the screen', last['inside'], last)
    # the Files screen lists the log, and can read and delete it
    pg.evaluate("() => { fiKey = 'wardrive'; show('files'); }")
    pg.wait_for_timeout(2000)
    fi = pg.evaluate("""() => ({folders: [...document.querySelectorAll('[data-fifolder]')].map(e => e.dataset.fifolder),
        head: document.getElementById('fi-head').textContent,
        items: [...document.querySelectorAll('#fi-items .it')].map(e => e.textContent),
        note: document.getElementById('fi-note').textContent})""")
    check('Files has a folder for the survey logs', 'wardrive' in fi['folders'], fi['folders'])
    check('...and lists the log that was just written',
          any('wardrive-' in t for t in fi['items']), fi['items'][:3])
    check('...and says why they are worth clearing down',
          'network names and places' in fi['note'], fi['note'][-90:])
    # the Index entry
    idx = pg.evaluate("() => IDX.filter(e => e[0].includes('wardrive')).map(e => [e[0], e[3], e[4], e[5]])")
    check('the Index has it as a tool, not as something left out', idx == [['wardrive', 'inside',
          'Home → Wi-Fi → Survey log', 'wardrive']], idx)
    hits = pg.evaluate("""() => ['wardrive', 'wigle', 'gps', 'site survey', 'where heard'].map(
        q => IDX.filter(e => (e[1] + ' ' + e[2]).toLowerCase().includes(q)).map(e => e[0]))""")
    check('...and the names someone would type find it', all('wardrive' in h for h in hits), hits)
    note = pg.evaluate("() => IDX.filter(e => e[0] === 'wardrive').map(e => e[6])[0]")
    check('the entry corrects the reason it used to give', 'half wrong' in note and '3D fix' in note, note[:80])
    check('...and says nothing is uploaded', 'nothing is uploaded' in note)
    check('...and that it needs a fix rather than assuming one', 'writes NOTHING' in note)
    left = pg.evaluate("() => IDX.filter(e => e[3] === 'no').map(e => e[0])")
    check('WardriveMap is no longer under "not here"', left and not any('wardrive' in k for k in left), left)   # (the group's size changes as tools land)
    br.close()

# ------------------------------------------------------------------------------------------------ and off
r = post({'a': 'wardrive', 'cmd': 'off'})
check('the survey stops', r.get('ok') is True, (r.get('msg') or '')[:90])
check('...and the message sums it up', 'networks' in (r.get('msg') or '') and 'rows in' in (r.get('msg') or ''),
      r.get('msg'))
b = state('wd=1').get('wd') or {}
check('the state says it is off', b.get('on') is False, b)
check('...and keeps the last survey-s summary', (b.get('last') or {}).get('rows', 0) >= 10, b.get('last'))
after = open(files[0], encoding='utf-8').read()
check('the file is closed and intact', after.startswith('WigleWifi-1.6,') and len(after) >= len(raw), len(after))
check('stopping twice is not an error', post({'a': 'wardrive', 'cmd': 'off'}).get('ok') is True)
time.sleep(4)
check('nothing is appended once it is off', open(files[0], encoding='utf-8').read() == after)

# ------------------------------------------------------- and now the case that decides whether this is honest
# With no fix there is nothing to write down, and the screen has to say that rather than looking broken or
# quietly writing rows with no position. The stub GPS loses its fix while /tmp/digi-wd-nofix exists.
open('/tmp/digi-wd-nofix', 'w').close()
for _ in range(20):
    if not (state('wd=1').get('wardrive') or {}).get('fix'):
        break
    time.sleep(1)
nf = state('wd=1').get('wardrive') or {}
check('the GPS losing its fix is noticed', nf.get('fix') is None, nf.get('fix'))
r = post({'a': 'wardrive', 'cmd': 'on'})
check('a survey still starts with no fix', r.get('ok') is True, r.get('msg'))
check('...and says plainly that nothing will be written yet',
      'Nothing is written down until the GPS has a fix' in (r.get('msg') or ''), r.get('msg'))
time.sleep(12)
nf = state('wd=1').get('wardrive') or {}
check('it hears things anyway', (nf.get('heard') or 0) > 10, nf.get('heard'))
check('...counts them as sightings with no fix', (nf.get('nofix') or 0) > 10, nf.get('nofix'))
check('...and writes no rows at all', nf.get('rows') == 0, nf.get('rows'))
check('...leaving no second file behind', len(glob.glob(os.path.join(WDIR, '*.csv'))) == 1,
      glob.glob(os.path.join(WDIR, '*.csv')))
with sync_playwright() as pw:
    br = pw.chromium.launch()
    pg = br.new_page(viewport={'width': 1280, 'height': 480})
    pg.goto('http://127.0.0.1:8090/#wardrive', wait_until='networkidle')
    pg.wait_for_timeout(2500)
    t = pg.evaluate("() => ({two: document.getElementById('wd-2').textContent,"
                    " cls: document.getElementById('wd-2').className})")
    check('the screen says there is no fix, in those words', 'NO GPS FIX' in t['two'], t['two'])
    check('...and says how many it has heard and not written', 'nothing written down' in t['two'], t['two'])
    check('...marked as a problem rather than ordinary text', 'badc' in t['cls'], t['cls'])
    pg.evaluate("() => show('wifi')")
    pg.wait_for_timeout(1200)
    row = pg.evaluate("() => document.querySelector('#wr-wardrive .v').textContent")
    check('and the Wi-Fi screen-s row says NO FIX too', 'NO FIX' in row, row)
    br.close()
post({'a': 'wardrive', 'cmd': 'off'})
os.unlink('/tmp/digi-wd-nofix')

print('\n%s' % ('ALL PASS' if ok else 'SOMETHING FAILED'))
sys.exit(0 if ok else 1)
