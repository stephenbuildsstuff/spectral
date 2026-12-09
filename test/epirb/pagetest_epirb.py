# SPDX-License-Identifier: GPL-3.0-or-later
"""Distress-beacon reading through the kit's own page server and screen. Receive only, nothing saved."""
import os
REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # the checkout this test is in
import json, os, re, subprocess, sys, time, wave
import numpy as np
from playwright.sync_api import sync_playwright
sys.path.insert(0, (REPO + '/share'))
import epirb as ep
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


def state():
    return json.loads(subprocess.run(['curl', '-s', '--noproxy', '127.0.0.1',
                                      'http://127.0.0.1:8090/api/state'],
                                     capture_output=True, text=True).stdout)


# a recording with one real alert and one self-test in it (built here, in the test, never on the kit)
B1 = ('0101 0110 1110 0110 1000 0000 0100' '0000 0000 0010 0010 0000 0010 0000'
      '0000 1001 0110 0101 0101 0010 0101' '0000').replace(' ', '')
FRAME = ep.SYNC_BITS + ep.FRAME_NORMAL + B1
RATE = 48000


def burst(frame, self_test=False):
    if self_test:
        frame = frame[:15] + ep.FRAME_TEST + frame[24:]
    chips = []
    for b in frame:
        chips += [1, 0] if b == '1' else [0, 1]
    spc = RATE / (ep.BAUD * ep.CHIPS)
    lead = int(ep.CARRIER_MS / 1000.0 * RATE)
    n = lead + int(len(chips) * spc)
    ph = np.zeros(n)
    for i, c in enumerate(chips):
        a, z = lead + int(i * spc), lead + int((i + 1) * spc)
        ph[a:z] = 1.1 if c else -1.1
    return np.exp(1j * ph).astype(np.complex64)


recdir = os.path.expanduser('~kali/Recordings/Radio')
os.makedirs(recdir, exist_ok=True)
name = 'baseband_406025000Hz_20261201-140000.wav'
p = os.path.join(recdir, name)
quiet = (np.random.normal(0, 0.002, RATE // 2) + 1j * np.random.normal(0, 0.002, RATE // 2)).astype(np.complex64)
whole = np.concatenate([quiet, burst(FRAME), quiet, burst(FRAME, self_test=True), quiet])
with wave.open(p, 'wb') as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(RATE)
    i = np.empty(len(whole) * 2, dtype='<i2')
    i[0::2] = np.clip(whole.real, -1, 1) * 30000
    i[1::2] = np.clip(whole.imag, -1, 1) * 30000
    w.writeframes(i.tobytes())
subprocess.run(['chown', 'kali:kali', p], capture_output=True)

st0 = state().get('epirb') or {}
check('the kit reports the beacon reader, idle, with the band it is for',
      st0.get('running') is False and st0.get('band') == [406.0, 406.1], st0)
r = post({'a': 'rec_beacon', 'name': name})
check('a recording can be read for beacons', r.get('ok') is True, (r.get('msg') or '')[:70])
s = {}
for _ in range(90):
    s = state().get('epirb') or {}
    if s and not s.get('running') and (s.get('summary') or s.get('err')):
        break
    time.sleep(1)
check('...and it finishes', not s.get('running'), s.get('err') or 'still running')
bs = s.get('beacons') or []
check('...finding both bursts', len(bs) == 2, s.get('summary'))
check('...the first an alert, the second a self-test',
      bs and bs[0]['self_test'] is False and bs[1]['self_test'] is True, [b.get('self_test') for b in bs])
check('...both with the identity the specification prints for its sample beacon',
      all(b['hex_id'] == 'ADCD00800440401' for b in bs), [b.get('hex_id') for b in bs])
check('...country 366', all(b['country'] == 366 for b in bs), [b.get('country') for b in bs])
check('...error correction clean on both', all(b['bch1']['ok'] for b in bs))
check('...and the summary says what it found', '2 beacon bursts' in (s.get('summary') or '')
      and 'self-test' in (s.get('summary') or ''), s.get('summary'))
r = post({'a': 'rec_beacon', 'name': 'nope.wav'})
check('a recording that is gone is refused', r.get('ok') is False, (r.get('msg') or '')[:50])

with sync_playwright() as pw:
    br = pw.chromium.launch()
    pg = br.new_page(viewport={'width': 1280, 'height': 480})
    pg.goto('http://127.0.0.1:8090/', wait_until='networkidle')
    pg.wait_for_timeout(1200)
    box = pg.evaluate("""() => { const o=[]; const mb=window.menuBox;
      window.menuBox=(t,d,opts)=>{o.push({t:t,d:d,opts:(opts||[]).map(x=>x.t)});};
      epBox(); window.menuBox=mb; return o[o.length-1]; }""")
    check('the screen shows what was read', 'Distress beacons in' in (box.get('t') or ''), box.get('t'))
    check('...the alert and the self-test, each labelled',
          'DISTRESS' in (box.get('d') or '') and 'SELF-TEST' in (box.get('d') or ''),
          (box.get('d') or '')[:120])
    check('...with the 15 Hex ID on screen', 'ADCD00800440401' in (box.get('d') or ''))
    check('...and it says a real alert is already with a rescue centre',
          'rescue coordination centre' in (box.get('d') or ''))
    idx = pg.evaluate("() => IDX.filter(e => ['readbeacon','later-epirb'].includes(e[0])).map(e => [e[0], e[3]])")
    check('the Index has it as a tool, not as something unbuilt', idx == [['readbeacon', 'inside']], idx)
    hits = pg.evaluate("""() => ['epirb','406','distress','sarsat','plb'].map(
        q => IDX.filter(e => (e[1]+' '+e[2]).toLowerCase().includes(q)).map(e => e[0]))""")
    check('...and the names someone would type find it', all('readbeacon' in h for h in hits), hits)
    br.close()

print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
